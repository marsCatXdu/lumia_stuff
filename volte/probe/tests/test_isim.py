"""Run the WP8.1 ISIM lookup, card serializer and IMS status handlers offline."""

import struct
import unittest

import pefile
from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_card import Phone14, modem
from test_dm import PROXY, frame
from test_idl import scan_bytes, static_size
from test_ril import BLOB, CMD, HANDLE, OUTPUT, S4, S800, SP, STOP, VTABLE, Radio
from test_server import S4 as IMG
from test_server import SHIM
from test_status import OK, error
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

UIM = STOP + 0x4000
CARDS = STOP + 0x4100
CARD = STOP + 0x4200
APPS = STOP + 0x4300


def populate(u, kinds):
    u.mem_write(UIM + 4, word(6))
    u.mem_write(UIM + 0x34, word(1))
    u.mem_write(UIM + 0x40, word(CARDS) + word(CARDS + 4))
    u.mem_write(CARDS, word(CARD))
    u.mem_write(CARD + 4, word(6))
    u.mem_write(CARD + 0x28, word(APPS) + word(APPS + 4 * len(kinds)))
    for i, kind in enumerate(kinds):
        app = STOP + 0x4800 + 0x800 * i
        u.mem_write(APPS + 4 * i, word(app))
        u.mem_write(app + 4, word(6))
        u.mem_write(app + 0xC, word(HANDLE + i))
        u.mem_write(app + 0x14, word(kind))


class Sim(Radio):
    def reset(self, reply):
        super().reset(reply)
        populate(self.cpu, self.kinds)
        for k in [0x78A4, 0xDEEA4, 0xDF102, 0xDF17C]:
            v = self.base + k
            self.cpu.hook_add(UC_HOOK_CODE, self.intercept, begin=v, end=v)

    def intercept(self, u, pc, size, unused):
        off = pc - self.base
        if off == 0x78A4:
            u.mem_write(u.reg_read(REGS[1]), word(UIM))
            u.reg_write(UC_ARM_REG_R0, 0)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
        elif off in [0x227F4, 0xDEEA4, 0xDF102, 0xDF17C]:
            self.calls.append(off)
        else:
            super().intercept(u, pc, size, unused)


class Sim1520(Radio):
    def intercept(self, u, pc, size, unused):
        if pc - self.base == 0xD7CA0:
            u.reg_write(UC_ARM_REG_R0, 0x80004005)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            return
        super().intercept(u, pc, size, unused)


def ril_card(kinds):
    u, base, traps = guest(IMG)
    populate(u, kinds)
    u.mem_write(CMD, word(VTABLE))
    u.mem_write(VTABLE + 0x28, word(SHIM + 0xE01) + word(SHIM + 0xE05))
    u.mem_write(CARD + 0x14, word(5))
    u.mem_write(CARD + 0x24, word(len(kinds)))
    u.mem_write(CARD + 0x34, b"\0\1" + bytes(10))
    for p in (0x1DD640, 0x1E0080):
        u.mem_write(base + p, word(0))
    output = []

    def hook(vm, pc, size, ctx):
        a, b, c, _d = [vm.reg_read(r) for r in REGS]
        off = pc - base
        if pc == SHIM + 0xE00:
            raise AssertionError(hex(b))
        if pc == SHIM + 0xE04:
            assert int.from_bytes(vm.mem_read(b, 4), "little") == BLOB
            n = 28 + 324 * len(kinds)
            output.append(bytes(vm.mem_read(OUTPUT, n)))
            vm.emu_stop()
            return
        if pc in traps:
            sym = traps[pc]
            if sym == "memset":
                vm.mem_write(a, bytes([b]) * c)
            elif sym in ("memcpy", "memmove"):
                vm.mem_write(a, bytes(vm.mem_read(b, c)))
            else:
                raise AssertionError(sym)
            return
        if off == 0x78A4:
            vm.mem_write(b, word(UIM))
            rc = 0
        elif off == 0xED8FC:
            assert a == 20
            rc = BLOB
        elif off == 0xE6894:
            assert a == BLOB and b == 0 and c == 28 + 324 * len(kinds)
            vm.mem_write(BLOB, struct.pack("<5I", 1, 0, OUTPUT, 0, c))
            rc = BLOB
        elif off == 0xBEF60:
            vm.mem_write(b, b"\0")
            rc = 0
        else:
            return
        vm.reg_write(UC_ARM_REG_R0, rc)
        vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))

    u.hook_add(UC_HOOK_CODE, hook)
    u.reg_write(UC_ARM_REG_R0, CMD)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + 0x18C49, STOP, count=15000)
    assert len(output) == 1
    return output[0]


@unittest.skipUnless(IMG.is_file() and S4.is_file(), "Prepare RM-892 WMRil and QCCI")
class LookupTests(unittest.TestCase):
    def test_925_gate(self):
        # Execute the complete lookup with one synthetic slot. The same
        # messaging reply is available in both runs. Only ISIM reaches it.
        r = Sim(S4)
        path = [0x227F4, 0xDEEA4]
        for kinds in [[], [5], [5, 3], [6, 5], [1, 2, 3, 4, 5, 6]]:
            r.kinds = kinds
            self.assertEqual(r.status(error(52)), 0x80004005)
            self.assertEqual(r.calls, [*path, 0xDF17C])
        for kinds in [[7], [5, 7], [7, 5]]:
            r.kinds = kinds
            self.assertEqual(r.status(error(52)), 0x81000047)
            self.assertEqual(r.calls, [*path, 0xDF102, (5, 0x48, 20)])
            self.assertEqual(
                r.status(OK + tlv(0x10, b"\1") + tlv(0x11, b"\0\0")),
                (24, 15, 0, HANDLE + kinds.index(7), 1, 2, None),
            )

    @unittest.skipUnless(PROXY.is_file(), "Prepare the 925 proxy")
    def test_card_proxy_and_serializer(self):
        self.assertEqual(frame(0x4CA8), word(3) + word(0xD) + word(0x9876) + word(0))
        for kinds, qmi, expected in [
            ([5], (2,), "USIM 1   ISIM 0"),
            ([5, 7], (2, 5), "USIM 1   ISIM 1"),
            ([3, 7], (1, 5), "USIM 0   ISIM 1"),
        ]:
            with self.subTest(kinds=kinds):
                t = Phone14()
                t.replies[1] = (1, ril_card(kinds))
                t.direct[0] = modem(qmi)
                t.execute()
                self.assertEqual(t.exit, 0, t.msg)
                self.assertIn("Win " + expected, t.msg)
                self.assertIn("QMI " + expected, t.msg)

    def test_decoder(self):
        r = Radio(S4)
        svc = next(s for s in scan_bytes(IMG.read_bytes()) if s["service"] == "0xb")
        self.assertIn((0x2F, 43, 0), svc["reqs"])
        # Use the radio image's own base, independent of the relocated IDL copy.
        off = pefile.PE(str(IMG), fast_load=True).get_rva_from_offset(
            int(svc["offset"], 16)
        )
        for k, expected in [("reqs", 0), ("resps", 1308)]:
            msg = next(i for m, i, _ in svc[k] if m == 0x2F)
            self.assertEqual(static_size(r.image, r.base, off, msg), expected)
        for n in (0, 7, 32):
            raw = modem(aid=bytes(n)) + tlv(0x11, b"\1\0") + tlv(0x12, b"\1\1")
            body = r.decode(11, 1, 0x2F, raw, 1308)
            for pos, v in [
                (8, 1),
                (20, 1),
                (24, 1),
                (40, 2),
                (44, 2),
                (48, 7),
                (64, n),
                (120, 5),
                (124, 7),
                (140, n),
                (1296, 1),
                (1300, 1),
                (1304, 1),
            ]:
                self.assertEqual(body[pos], v)


@unittest.skipUnless(
    S800.is_file() and S800.with_name("WMRil.dll").is_file(), "Prepare RM-937 inputs"
)
class Compare1520(unittest.TestCase):
    def test_failed_lookup(self):
        # Only inject the lookup failure at the 1520 helper boundary.
        # Its own status handler decides whether to query IMSA anyway.
        radio = Sim1520(S800)
        self.assertEqual(radio.status(error(3)), 0x81000001)
        self.assertEqual(radio.calls, [(33, 0x21, 88)])
        self.assertEqual(
            radio.status(OK + tlv(0x11, word(2)) + tlv(0x14, word(1))),
            (540, 37, 0, 0, 2, 0, 2),
        )
        self.assertEqual(radio.calls, [(33, 0x21, 88), (18, 0x28, 276)])
