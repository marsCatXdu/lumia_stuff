"""Exercise the Mi 4 daemon's own request builders and response callbacks offline."""

import hashlib
import json
import struct
import unittest

import pefile
from test_arm import REGS, SELECTOR, TTY, response, word
from test_idl import initialize, scan_bytes
from test_status import error
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_MODE_THUMB,
    UC_PROT_EXEC,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

INPUTS = ROOT / "inputs"
DAEMON = INPUTS / "Mi4/qcImsQMIDaemon8974.dll"
CLIENT = INPUTS / "1520gb/qccium8974.dll"
CONTEXT = STOP + 0x1000
RECEIVER = 0x50000000
HANDLE = 123


@unittest.skipUnless(
    DAEMON.is_file() and CLIENT.is_file(), "Prepare Mi 4 and 1520 inputs first"
)
class Donor(unittest.TestCase):
    def setUp(self):
        manifest = json.loads((ROOT / "replay/inputs.json").read_text())
        for path in (DAEMON, CLIENT):
            self.assertEqual(
                hashlib.sha256(path.read_bytes()).hexdigest(),
                manifest[path.relative_to(INPUTS).as_posix()]["sha256"],
            )
        self.objects = {
            int(s["service"], 16): int(s["offset"], 16)
            for s in scan_bytes(DAEMON.read_bytes())
        }
        pe = pefile.PE(str(DAEMON), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        cpu = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(
            self.base, pe.OPTIONAL_HEADER.SizeOfImage, UC_PROT_READ | UC_PROT_EXEC
        )
        cpu.mem_write(self.base, pe.get_memory_mapped_image())
        cpu.mem_protect(self.base + 0x1D000, 0x5000, UC_PROT_READ | UC_PROT_WRITE)
        cpu.mem_map(STOP, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
        cpu.mem_map(RECEIVER, 4096, UC_PROT_READ | UC_PROT_EXEC)
        cpu.mem_write(RECEIVER, b"\x70\x47")
        cpu.mem_write(CONTEXT + 8, word(RECEIVER | 1))
        self.sent, self.delivered = [], []
        # Stub memset, logging, asynchronous send, event notification and
        # the next consumer. Both the builder and callback execute ARM code.
        for pc in [self.base + n for n in (0x9618, 0x8B34, 0x95D0, 0x2A60)] + [
            RECEIVER
        ]:
            cpu.hook_add(UC_HOOK_CODE, self.stub, begin=pc, end=pc)

    def stub(self, cpu, pc, size, unused):
        a, b, c, d = [cpu.reg_read(reg) for reg in REGS]
        result = 0
        if pc == self.base + 0x9618:
            assert 0 <= c <= 1024
            cpu.mem_write(a, bytes([b]) * c)
            result = a
        elif pc == self.base + 0x95D0:
            dst, length, callback, ctx = struct.unpack(
                "<4I", cpu.mem_read(cpu.reg_read(UC_ARM_REG_SP), 16)
            )
            assert a == HANDLE and ctx == CONTEXT and d <= 1024
            self.sent.append(
                (b, bytes(cpu.mem_read(c, d)) if d else b"", dst, length, callback)
            )
        elif pc == RECEIVER:
            assert a == CONTEXT and 0 < d <= 1024
            self.delivered.append((b, bytes(cpu.mem_read(c, d))))
        cpu.reg_write(UC_ARM_REG_R0, result)
        cpu.reg_write(UC_ARM_REG_PC, cpu.reg_read(UC_ARM_REG_LR))

    def codec(self, sid, msg, data, reply_size=None):
        # Run the 8974 client separately. Both images prefer the same base.
        decode = reply_size is not None
        symbol = b"qmi_idl_message_decode" if decode else b"qmi_idl_message_encode"
        table, base, entry, cpu, _ = initialize(CLIENT, DAEMON, symbol)
        obj = base + table.get_rva_from_offset(self.objects[sid])
        src, dst, count = STOP + 0x1000, STOP + 0x3000, STOP + 0x4000
        if data:
            cpu.mem_write(src, data)
        cpu.mem_write(count, b"\xff" * 4)
        cpu.mem_write(SP, struct.pack("<4I", len(data), dst, reply_size or 512, count))
        self.assertEqual(call(cpu, entry, [obj, int(decode), msg, src]), 0)
        length = (
            reply_size if decode else int.from_bytes(cpu.mem_read(count, 4), "little")
        )
        self.assertLessEqual(length, 512)
        return bytes(cpu.mem_read(dst, length))

    def request(self, rva, msg, size, cb, before=()):
        self.assertEqual(call(self.cpu, self.base + rva, [HANDLE, CONTEXT]), 0)
        self.assertEqual([item[0] for item in self.sent], [*before, msg])
        mid, req, self.dst, self.size, self.cb = self.sent[-1]
        self.assertEqual((mid, self.size, self.cb - self.base), (msg, size, cb | 1))
        return req

    def reply(self, sid, msg, blob):
        body = self.codec(sid, msg, blob, self.size)
        self.cpu.mem_write(self.dst, body)
        self.cpu.mem_write(SP, struct.pack("<II", CONTEXT, 0))  # transport OK
        self.delivered.clear()
        call(self.cpu, self.cb, [HANDLE, msg, self.dst, self.size])
        return body

    def test_voice_domain(self):
        req = self.request(0x668C, 0x41, 76, 0x6560)
        self.assertEqual(req, bytes(16) + b"\1\1")
        self.assertEqual(self.codec(9, 0x41, req), SELECTOR)
        for blob, expected in [
            (error(1), None),
            (response(9, 0x41, TTY), None),
            (response(9, 0x41, SELECTOR), 3),
        ]:
            with self.subTest(blob=blob):
                body = self.reply(9, 0x41, blob)
                if blob == error(1):
                    self.assertEqual(struct.unpack_from("<II", body), (1, 1))
                if expected is not None:
                    self.assertEqual(
                        struct.unpack_from("<B3xI", body, 68), (1, expected)
                    )
                    self.assertEqual(self.delivered, [(0x41, body)])
                else:
                    self.assertFalse(self.delivered)

    def test_nas_preference(self):
        # The donor also requests NAS indications. Capture the send only.
        req = self.request(0x1740, 0x73, 32, 0x163C, before=(3,))
        self.assertEqual(req, b"")
        body = self.reply(3, 0x73, error(71))
        self.assertEqual(struct.unpack_from("<II", body), (1, 71))
        self.assertFalse(self.delivered)
        body = self.reply(3, 0x73, response(3, 0x73))
        self.assertEqual(self.delivered, [(0x73, body)])

    def check_settings(self, builder, msg, length, cb, code):
        # These two helpers pass NULL and length zero to QCCI. Their IDL
        # tables use a one-byte C placeholder for a zero-length wire body.
        self.assertEqual(self.request(builder, msg, length, cb), b"")
        self.assertEqual(self.codec(18, msg, b"\0"), b"")
        body = self.reply(18, msg, error(code))
        self.assertEqual(struct.unpack_from("<II", body), (1, code))
        self.assertEqual(self.delivered, [(msg, body)])

    def test_qipcall(self):
        self.check_settings(0x4080, 0x37, 72, 0x3F28, 213)

    def test_voip(self):
        self.check_settings(0x3C20, 0x29, 188, 0x3AC8, 3)
