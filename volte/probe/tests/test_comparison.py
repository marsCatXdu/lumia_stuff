"""Probe 0.18. Simulate two isolated listener ports and an IMSA IPC client.
Only synthetic peer states, endpoints, clock, packets and status replies.
"""

import struct
import unittest

import test_directory as t
from test_arm import STACK, Phone, tlv, word
from test_catalog import IPC
from test_status import OK, error
from test_stock import DLL, StockPhone
from test_watch import ADD, BASE, DATA, DCM, PORT, REMOVE, Router, Watch, packet
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R9,
    UC_ARM_REG_SP,
)

RTP = 40
IDS = (DCM, RTP)
Q3 = error(3)
GO = [(ADD, DCM), (ADD, RTP), (REMOVE, RTP), (REMOVE, DCM)]
REG = OK + tlv(16, b"\1") + tlv(18, word(2)) + tlv(19, b"PRIVATE")
VOICE = OK + tlv(17, word(2)) + tlv(20, word(1))


class Routed(Router):
    def __init__(self, ready=1, mask=1, level=2, fail=0):
        super().__init__()
        self.fail = fail
        self.sent = []
        link = t.DATA + 0x5000
        route = link + 0x40
        self.put(BASE + 0x7B2C, link)
        self.put(link, route)
        self.u.mem_write(
            route,
            struct.pack(
                "<9I", 0, 1, 0, 0xFFFFFFFE, route + 0x40, mask, level, 0, ready
            ),
        )
        self.put(route + 0x4C, t.SHIM + 0x305)
        self.stubs[t.SHIM + 0x304] = "send"

    def observe(self, u, pc, size, data):
        if pc == BASE + 0x1CFC:
            return
        super().observe(u, pc, size, data)

    def stub(self, u, pc, size, data):
        if self.stubs[pc] != "send":
            return super().stub(u, pc, size, data)
        frag = u.reg_read(UC_ARM_REG_R1)
        addr, n, p, m = struct.unpack("<4I", u.mem_read(frag, 16))
        self.sent.append(
            (
                struct.unpack("<8I", u.mem_read(addr, n)),
                struct.unpack("<5I", u.mem_read(p, m)),
            )
        )
        u.reg_write(UC_ARM_REG_R0, self.fail)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


class Comparison(Watch):
    variant = "Compare"

    def __init__(self, case="ok", wire=None, router=None, app=True):
        assert app
        super().__init__(case, wire, router)
        self.live = set()
        self.changes = []
        self.phases = []
        self.frames_out = [Q3] * 8
        self.ready = -1
        self.ports = []
        self.windows = []
        self.awaited = {}

    def lookup(self, sid):
        if sid == 33:
            return super().lookup(sid)
        assert sid in IDS
        if self.router:
            return self.router.query(IPC, word(sid) + bytes(8) + word(8), 136)
        n = self.directory.count(sid)
        if self.case == "after" and sid == RTP and len(self.changes) == 4:
            return b"", 5
        if sid == RTP and (self.case == "busy" or (self.case == "appeared" and n == 4)):
            return struct.pack("<6I", 1, 1, sid, 2, 1, PORT + 4), 0
        if sid not in self.live:
            return b"", 1168
        node = 2 if self.case == "foreign" and sid == RTP else 1
        return struct.pack("<6I", 1, 1, sid, 1, node, PORT + IDS.index(sid)), 0

    def answer(self, sid, msg):
        assert sid == 33 and msg in (32, 33)
        i = len(self.phases)
        self.phases.append((tuple(sorted(self.live, reverse=True)), msg))
        if self.case == "slow" and self.live:
            self.elapsed += 1800
        return self.frames_out[i]

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return 0x123ABCDE + self.elapsed
        if name == "Sleep":
            self.elapsed += a
        if name == "GetLastError":
            return self.last
        if name == "CreateFileW" and self.string(a) == r"\\.\IPC":
            assert c == 3 and p[0] == 3
            if b == 0x80000000:
                return self.new(81)
            assert b == 0xC0000000 and p[1] == 0x40000000
            self.ports.append(82 + len(self.ports))
            assert len(self.ports) <= 2
            return self.new(self.ports[-1])
        if name == "CreateEventW":
            assert (a, b, c, d) == (0, 1, 0, 0)
            self.serial += 1
            if self.case == "event" and self.serial == 8:
                return self.fail(8)
            return self.new(90 + self.serial)
        if name == "DeviceIoControl":
            assert a in self.owned
            if a == 81:
                sid = self.get(c)
                assert b == IPC and d == 16 and p[1] == 136 and not p[3]
                assert self.u.mem_read(c, d) == word(sid) + bytes(8) + word(8)
                self.directory.append(sid)
                reply, e = self.lookup(sid)
                if e:
                    return self.fail(e)
                self.u.mem_write(p[0], reply)
                self.put(p[2], len(reply))
                return 1
            i = self.ports.index(a)
            sid = IDS[i]
            assert p[0] == p[1] == 0
            if b == DATA:
                assert not self.changes and c == d == 0
                self.awaited[a] = p[3]
                return self.queue(p[3], p[2], 91 + i * 4, len(self.wire or b""))
            assert b in (ADD, REMOVE) and len(self.awaited) == 2
            rec = bytes(self.u.mem_read(c, d))
            assert rec == word(sid) + word(1)
            self.changes.append((b, sid))
            if self.router:
                assert self.router.change(b, rec, PORT + i) == (0, 8)
            if b == ADD:
                assert sid not in self.live and self.serial == 8
                self.live.add(sid)
                if self.case == "partial" and i:
                    return self.fail(31)
            else:
                assert sid in self.live
                if self.case == "stuck" and i:
                    return self.fail(5)
                self.live.remove(sid)
            if self.case == "async":
                return self.queue(p[3], p[2], (92 if b == ADD else 94) + 4 * i, 8)
            self.put(p[2], 8)
            return 1
        if name == "WaitForMultipleObjectsEx":
            assert a == 2 and not c and not p[0] and self.live
            assert bytes(self.u.mem_read(b, 8)) == word(91) + word(95)
            if self.case == "wait-error":
                return self.fail(6, -1)
            if self.wire is not None and (
                self.case == "first" or (RTP in self.live and len(self.phases) == 5)
            ):
                self.ready = int(self.case != "first")
                return self.ready
            if d:
                self.windows.append(d)
            self.elapsed += d
            return 258
        if name == "WaitForSingleObject" and a >= 91:
            assert a in self.owned
            if a in (91, 95) and b == 0:
                return 0 if self.ready == (a - 91) // 4 else 258
            assert b in (400, 500)
            return 0
        if name == "CancelIoEx":
            assert b == self.awaited[a] and b not in self.cancel
            self.cancel.append(b)
            return 1
        if name == "GetOverlappedResult":
            assert self.over[b] == c and b not in self.done and d == 0
            self.done.append(b)
            if b in self.cancel and not (self.case == "late" and a == 83):
                return self.fail(995)
            self.put(c, self.results[b])
            return 1
        if name == "ReadFile":
            assert a == 82 + self.ready and self.buffer is None and c == len(self.wire)
            assert self.get(p[0] + 16) == 93 + 4 * self.ready
            self.buffer = b
            frame = self.router.receive(self.wire) if self.router else self.wire
            self.u.mem_write(b, frame)
            self.put(d, c)
            return 1
        if name == "CloseHandle" and a >= 81:
            self.owned.remove(a)
            return 1
        if name == "qmi_client_get_service_list":
            assert self.get(a + 8) == 33
            rc = Phone.dispatch(self, name, a, b, c, d, p)
            if not rc:
                self.put(b, 0x100101 if self.case == "qmux" else 0x100)
                self.put(b + 4, int(self.case == "bad-node"))
                self.put(b + 8, PORT + 8)
            return rc
        if name == "qmi_client_init":
            assert (
                self.get(a) == 0x100
                and self.get(a + 4) == 0
                and self.get(a + 8) == PORT + 8
            )
            assert self.get(b + 8) == 33 and c == d == p[0] == 0
            self.opens.append(33)
            self.put(p[1], 1033)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            assert a == 1033 and d == 0 and p[1] == 16384 and p[3] == 1000
            blob = self.answer(a - 1000, b)
            if blob is None:
                return -3
            self.u.mem_write(p[0], blob)
            self.put(p[2], len(blob))
            return 0
        if name in (
            "qmi_client_release",
            "WriteFile",
            "FlushFileBuffers",
            "OutputDebugStringA",
        ):
            assert not set(self.ports).intersection(self.owned)
            if name == "WriteFile":
                assert a == 42
        return Phone.dispatch(self, name, a, b, c, d, p)


class RealClient(StockPhone, Comparison):
    variant = "Compare"

    def transport(self, name, a, b, c, d, p):
        if name == "lookup" and p[0]:
            assert c == 33 and d == 1
            self.put(p[0], 1)
            self.u.mem_write(p[1], self.record)
            return 1
        if name == "addrlen":
            return 8
        if name == "open":
            assert self.get(p[0]) == 0 and self.get(p[0] + 4) == PORT + 8 and c == 33
            self.opens.append(c)
            self.client = b
            return 1000 + c
        if name == "send":
            assert self.get(b) == 0 and self.get(b + 4) == PORT + 8
            # The base test transport keys frames by SID. Pass it a separate
            # lookup key after checking the address supplied by the real DLL.
            self.put(0x7001F8E0, 33)
            b = 0x7001F8E0
        return super().transport(name, a, b, c, d, p)

    def expected(self, sid, msg):
        assert sid == 33 and msg in (32, 33)
        return b""

    def respond(self, sid, msg, request):
        return self.answer(sid, msg)

    def map_endpoint(self):
        # Original QCCI IPC directory-to-endpoint copy for a synthetic lookup.
        save = self.u.context_save()
        addr = 0x70018000
        self.u.mem_write(addr, struct.pack("<6I", 1, 1, 33, 1, 0, PORT + 8))
        self.put(STACK + 0x54, addr + 128)
        for reg, value in [
            (UC_ARM_REG_R5, addr + 64),
            (UC_ARM_REG_R6, addr),
            (UC_ARM_REG_R9, 0),
            (UC_ARM_REG_SP, STACK),
        ]:
            self.u.reg_write(reg, value)
        self.u.emu_start(self.base + 0x52D7, self.base + 0x5318, count=200)
        assert self.u.reg_read(UC_ARM_REG_PC) == self.base + 0x5318
        self.record = bytes(self.u.mem_read(addr + 128, 20))
        assert self.record == word(0x100) + word(0) + word(PORT + 8) + bytes(8)
        self.u.context_restore(save)


class ComparisonTests(unittest.TestCase):
    def check(self, phone, rc=0):
        log = phone.execute()
        self.assertEqual(phone.exit, rc, phone.msg)
        self.assertFalse(phone.owned)
        self.assertEqual(phone.opens, phone.released)
        self.assertEqual(set(phone.done), set(phone.over))
        self.assertEqual(len(phone.dialogs), 2)
        status = phone.dialogs[1]
        self.assertIn("data and media", phone.dialogs[0])
        self.assertLessEqual(len(status.splitlines()), 11)
        self.assertLessEqual(max(map(len, status.splitlines())), 30)
        for secret in ("PRIVATE", "49111", "56789", str(PORT), str(PORT + 8)):
            self.assertNotIn(secret, log + phone.msg + "".join(phone.debug))
        if phone.buffer:
            self.assertEqual(
                bytes(phone.u.mem_read(phone.buffer, len(phone.wire))),
                bytes(len(phone.wire)),
            )
        return status

    def test_rm892_screen(self):
        for mode in ("ok", "async", "two-routes"):
            phone = Comparison(mode)
            self.assertEqual(
                self.check(phone).splitlines(),
                [
                    "IMSA N0  D/R 0/0",
                    "Pre  Q3/Q3",
                    "DCM  Q3/Q3",
                    "Both  Q3/Q3",
                    "Post  Q3/Q3",
                    "No packet observed",
                    "Add OK/OK   Drop OK/OK",
                    "Close OK/OK  After 0/0",
                    "Err 0/0  Rel 0  Exit 0",
                ],
            )
            self.assertEqual(phone.changes, GO)
            self.assertEqual(phone.windows, [1000, 1500, 5500])
            self.assertEqual(
                phone.phases,
                [(names, msg) for names in [(), (DCM,), IDS, ()] for msg in (32, 33)],
            )
            self.assertEqual(phone.opens, [33])

    def test_cancel(self):
        for case in ("cancel", "back", "null", "stranger", "ui-error"):
            phone = Comparison(case)
            self.assertEqual(phone.execute(), "")
            self.assertFalse(
                hasattr(phone, "worker")
                or phone.opens
                or phone.directory
                or phone.changes
            )

    def test_guards(self):
        for case in (
            "busy",
            "missing",
            "different",
            "v2",
            "qmux",
            "bad-node",
            "no-imsa",
            "event",
            "same-family",
        ):
            phone = Comparison(case)
            self.assertIn("Skipped", self.check(phone, 1))
            self.assertEqual(phone.changes, [])
        for case, n in (("export", 11), ("denied", 10)):
            phone = Comparison(case)
            self.assertIn("Skipped publication", self.check(phone, n))
            self.assertFalse(phone.directory)
        for reply in (None, REG, error(71), b"bad", Q3 + Q3, OK + tlv(16, b"\0\0")):
            phone = Comparison()
            phone.frames_out[0] = reply
            self.assertIn("Skipped", self.check(phone, 1))
            self.assertFalse(phone.ports)

    def test_change(self):
        t1 = Comparison()
        t1.frames_out[2:4] = [REG, VOICE]
        self.assertIn(
            "DCM  OK/OK\nBoth  -/-\nPost  Q3/Q3\nDCM R 1/2 V 2/1", self.check(t1)
        )
        self.assertEqual(t1.changes, [GO[0], GO[3]])
        t2 = Comparison()
        t2.frames_out[4:6] = [OK + tlv(16, b"\0"), OK]
        self.assertIn("Both R 0/? V ?/?", self.check(t2))
        self.assertEqual(t2.changes, GO)
        t3 = Comparison()
        t3.frames_out[4] = error(52)
        self.assertIn("Both  Q52/Q3", self.check(t3))
        self.assertEqual(t3.windows, [1000, 1500])
        t4 = Comparison()
        t4.frames_out[6:] = [REG, VOICE]
        self.assertIn("Post R 1/2 V 2/1", self.check(t4))

    def test_interruptions(self):
        first = Comparison("first", packet())
        self.assertIn("DCM in D  Msg 32", self.check(first, 1))
        self.assertEqual(first.changes, [GO[0], GO[-1]])
        self.assertEqual(len(first.phases), 4)
        for frame, out in [
            (packet(code=35), "35"),
            (packet(node=2), "?"),
            (packet(flag=2), "?"),
            (packet(length=1), "?"),
        ]:
            phone = Comparison(wire=frame)
            result = self.check(phone, 1)
            self.assertIn("RTP in B  Msg " + out, result)
            self.assertIn("Both  Q3/-", result)
            self.assertEqual(phone.changes, GO)
        for i in (2, 4, 5):
            phone = Comparison()
            phone.frames_out[i] = None
            self.assertIn("T-3", self.check(phone, 1))
            self.assertEqual(phone.changes, [GO[0], GO[-1]] if i == 2 else GO)

    def test_cleanup(self):
        for case, marker in [
            ("stuck", "Stop. Restart phone."),
            ("after", "Stop. Restart phone."),
            ("foreign", "Both  -/-"),
            ("partial", "Add OK/E31"),
            ("late", "RTP in B late"),
            ("release-failed", "Rel -"),
        ]:
            phone = Comparison(case)
            self.assertIn(marker, self.check(phone, 1))
            self.assertEqual(phone.changes, GO)
        for case in ("appeared", "wait-error", "slow"):
            phone = Comparison(case)
            self.check(phone, 1)
            self.assertEqual(phone.changes, [GO[0], GO[-1]])

    @unittest.skipUnless(t.I_PATH.is_file(), "Prepare RM-892 IPC driver")
    def test_router_visibility(self):
        for setting in ({}, {"ready": 0}, {"mask": 0}, {"level": 4}, {"fail": 1}):
            link = Routed(**setting)
            phone = Comparison(router=link)
            self.assertIn("After 0/0", self.check(phone))
            self.assertEqual(
                link.local,
                [
                    (event, sid, 1, 1, PORT + IDS.index(sid))
                    for event, sid in [(1, DCM), (1, RTP), (2, RTP), (2, DCM)]
                ],
            )
            expected = []
            if not setting or "fail" in setting:
                for action, sid in GO:
                    code = 4 if action == ADD else 5
                    expected.append(
                        (
                            (1, code, 1, 0xFFFFFFFE, 0, 20, 0, 0xFFFFFFFE),
                            (code, sid, 1, 1, PORT + IDS.index(sid)),
                        )
                    )
            self.assertEqual(link.sent, expected)

    @unittest.skipUnless(
        t.I_PATH.is_file() and DLL.is_file(), "Prepare 925 client and IPC"
    )
    def test_client_and_driver(self):
        for wire in (None, packet(code=35)):
            phone = RealClient("reply")
            phone.router = Routed()
            phone.map_endpoint()
            phone.wire = wire
            result = self.check(phone, int(wire is not None))
            self.assertIn("After 0/0", result)
            self.assertEqual(phone.opens, [33])
            self.assertEqual(len(phone.router.sent), 4)
            self.assertEqual(len(phone.frames), 7 if wire else 8)
            self.assertEqual(
                phone.frames,
                [(33, msg, i + 1) for i, (_, msg) in enumerate(phone.phases)],
            )
            if wire:
                self.assertIn("RTP in B  Msg 35", result)
