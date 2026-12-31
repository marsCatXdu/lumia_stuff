"""Optional interoperability tests against the pinned 925 QCCI DLL in Unicorn."""

import hashlib
import struct
import unittest
from pathlib import Path

import pefile
from test_arm import QUERIES, STOP, Phone, expected_payload, response
from unicorn.arm_const import UC_ARM_REG_PC, UC_ARM_REG_R1, UC_ARM_REG_R2

ROOT = Path(__file__).resolve().parents[2]
DLL = ROOT / "inputs/925sg/qccium8960.dll"
HASH = "7b6fb1f9a0c574b299554f492cc2995239d9af7f57d47875e3f58dc408ab84b9"


class StockPhone(Phone):
    """Run the app or console build with all four original QCCI exports.

    Windows calls are stubs. Device handles always fail. The optional test
    transport lives entirely in Unicorn memory. No writes to the source DLL.
    """

    def __init__(self, mode):
        super().__init__(app=mode in ("reply", "denied"))
        self.mode = mode
        raw = DLL.read_bytes()
        if hashlib.sha256(raw).hexdigest() != HASH:
            raise ValueError("This test only accepts the recorded 925 client.")
        pe = pefile.PE(data=raw)
        base = self.base = pe.OPTIONAL_HEADER.ImageBase
        self.u.mem_map(base, pe.OPTIONAL_HEADER.SizeOfImage)
        self.u.mem_write(base, pe.get_memory_mapped_image())
        self.exports = {
            e.name.decode(): base + e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
        }
        for lib in pe.DIRECTORY_ENTRY_IMPORT:
            for e in lib.imports:
                self.put(e.address, self.trap("stock." + e.name.decode()))
        self.heap = 0x71000000
        self.u.mem_map(self.heap, 0x100000)
        self.paths, self.frames, self.waits = [], [], []
        self.signaled = False
        if mode == "denied":
            # Process attach registers the real transports. The radio, IPC
            # and QMUX device handles are unavailable in this experiment.
            assert self.invoke(self.exports["DllMain"], base, 1, 0) == 1
            assert self.u.reg_read(UC_ARM_REG_PC) == STOP
        elif mode in ("reply", "timeout"):
            # A single artificial transport in the emulator's data section.
            # Count, table and context RVAs are specific to this DLL build.
            table = 0x7001F800
            self.put(base + 0xA580, 1)
            self.put(base + 0xA584, table)
            self.put(base + 0xA588, 0xABCD)
            for i, name in enumerate(("open", "send", "close", "lookup", "addrlen")):
                self.put(table + 4 * i, self.trap("transport." + name))

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress":
            return self.exports[self.string(b, False)]
        if name.startswith("transport."):
            return self.transport(name[10:], a, b, c, d, p)
        if not name.startswith("stock."):
            return super().dispatch(name, a, b, c, d, p)

        fn = name[6:]
        if fn in (
            "printf",
            "RegisterTraceGuidsW",
            "InitializeCriticalSection",
            "EnterCriticalSection",
            "LeaveCriticalSection",
            "DeleteCriticalSection",
            "free",
            "OutputDebugStringA",
        ):
            return 0
        if fn in ("CreateFileW", "CreateFileA"):
            self.paths.append(self.string(a, fn == "CreateFileW"))
            return -1
        if fn == "GetLastError":
            return 5
        if fn == "CloseHandle":
            return 1
        if fn == "CreateEventW":
            return 300
        if fn in ("SetEvent", "ResetEvent"):
            self.signaled = fn == "SetEvent"
            return 1
        if fn == "WaitForSingleObject":
            if b == 0xFFFFFFFF:
                return 0  # Simulate completion of transport close.
            self.waits.append(b)
            return 0 if self.signaled else 258
        if fn == "malloc":
            ptr = self.heap
            self.heap += (a + 15) & ~15
            assert self.heap <= 0x71100000
            return ptr
        if fn == "memset":
            self.u.mem_write(a, bytes([b & 255]) * c)
            return a
        if fn == "memcpy":
            if c:
                self.u.mem_write(a, bytes(self.u.mem_read(b, c)))
            return a
        if fn == "memcmp":
            return int(self.u.mem_read(a, c) != self.u.mem_read(b, c))
        if fn == "sprintf_s":
            self.u.mem_write(a, b"\0")
            return 0
        raise AssertionError(fn)

    frame_sizes = (7, 11, 12, 14, 15)
    respond = staticmethod(response)

    def expected(self, sid, msg):
        n = sum(1 for s, m, t in self.frames if (s, m) == (9, 0x41))
        return expected_payload(sid, msg, n)

    def transport(self, name, a, b, c, d, p):
        if name == "lookup":
            assert a == 0xABCD and b == 0 and d == (2 if c == 9 else 1)
            if p[0]:
                assert self.get(p[0]) >= 1
                self.put(p[0], 1)
                self.put(p[1], 0)
                self.put(p[1] + 4, c)
            return 1
        if name == "addrlen":
            return 4
        if name == "open":
            assert a == 0xABCD and self.get(p[0]) == c and p[1] == 16384
            self.opens.append(c)
            self.client = b
            return 1000 + c
        if name == "send":
            sid = a - 1000
            assert self.get(b) == sid and d in self.frame_sizes
            flag, txn, msg, length = struct.unpack("<BHHH", self.u.mem_read(c, 7))
            expected = self.expected(sid, msg)
            assert flag == 0 and length == len(expected) and d == 7 + length
            assert bytes(self.u.mem_read(c + 7, length)) == expected
            self.frames.append((sid, msg, txn))
            if self.mode == "timeout":
                return 0
            # Deliver a well-formed synthetic response synchronously through
            # the stock receive routine. Return to the caller of send.
            payload = self.respond(sid, msg, expected)
            frame = struct.pack("<BHHH", 2, txn, msg, len(payload)) + payload
            addr = 0x7001F900
            self.u.mem_write(addr, frame)
            self.u.reg_write(UC_ARM_REG_R1, addr)
            self.u.reg_write(UC_ARM_REG_R2, len(frame))
            self.u.reg_write(UC_ARM_REG_PC, self.base + 0x1661)
            return self.client  # R0
        if name == "close":
            self.released.append(a - 1000)
            return 0
        raise AssertionError(name)


@unittest.skipUnless(DLL.is_file(), "Prepare the 925 client in volte/inputs first")
class StockTests(unittest.TestCase):
    def test_no_registered_transport(self):
        phone = StockPhone("empty")
        log = phone.execute()
        self.assertEqual(phone.exit, 12)
        self.assertEqual(log.count("list_rc=-2\r\n"), 6)
        self.assertEqual(phone.paths, [])
        self.assertEqual(phone.seen, [])

    def test_device_access_denied(self):
        phone = StockPhone("denied")
        log = phone.execute()
        self.assertEqual(phone.exit, 12)
        self.assertEqual(log.count("list_rc=-2\r\n"), 6)
        self.assertEqual(phone.paths.count(r"\\.\IPC"), 6)
        self.assertEqual(phone.paths.count(r"\\.\QMUX\QmuxDevice"), 36)
        self.assertIn("Lookup DMS/IMS/IMSA -2/-2/-2", phone.msg)
        self.assertEqual(phone.frames, [])

    def test_synthetic_transport(self):
        for mode in ("timeout", "reply"):
            with self.subTest(mode=mode):
                phone = StockPhone(mode)
                log = phone.execute()
                self.assertEqual(phone.opens, [2, 3, 9, 1, 18, 33])
                self.assertEqual([(sid, msg) for sid, msg, _ in phone.frames], QUERIES)
                self.assertEqual(
                    [txn for _, _, txn in phone.frames],
                    [1, 1, 2, 3, 1, 2, 3, 4, 1, 2, 3, 1, 2, 3, 4, 5, 6, 7, 1, 2, 3],
                )
                self.assertEqual(phone.waits, [2000] * 21)
                self.assertNotIn("PRIVATE", log)
                self.assertEqual(log.count("release_rc=0\r\n"), 6)
                if mode == "timeout":
                    self.assertEqual(phone.exit, 13)
                    self.assertEqual(log.count("transport_rc=-3\r\n"), 21)
                else:
                    self.assertEqual(phone.exit, 0)
                    self.assertIn("successful_gets=21", log)
                    self.assertIn("IMSA 0.0 OK/OK", phone.msg)
                    self.assertIn("Voice 2/1", phone.msg)


if __name__ == "__main__":
    unittest.main()
