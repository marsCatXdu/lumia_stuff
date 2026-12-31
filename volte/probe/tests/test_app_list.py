"""Follow synthetic UIM application types through the RM-892 driver and app."""

import unittest

from test_arm import REGS, word
from test_callbacks import guest
from test_card import SCREEN, Phone14, modem
from test_isim import IMG, Sim, ril_card
from test_radio import error as ril_error
from test_ril import S4, Radio
from test_status import error
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP


def generate(raw):
    """Capture app insertion types before any app-specific service startup.
    Model driver/service references, generated handles, the allocator, per-app
    setup success and the insertion sink. Execute both stock creation paths.
    """
    assert len(raw) == 1308
    vm, base, traps = guest(IMG)
    svc, ref, card, slot, drv, heap = [STOP + i * 0x1000 for i in (1, 2, 3, 4, 5, 16)]
    vm.mem_map(heap, 0x20000)
    vm.mem_write(ref, word(card))
    vm.mem_write(slot, raw[24 : 24 + 628])
    vm.mem_write(drv, word(100))
    vm.mem_write(svc, word(100))
    vm.mem_write(card + 4, word(100))
    for i in (0x1DD640, 0x1E0080):
        vm.mem_write(base + i, word(0))
    types = []

    def get(a):
        return int.from_bytes(vm.mem_read(a, 4), "little")

    def hook(u, pc, size, ctx):
        nonlocal heap
        a, b, c, _ = [u.reg_read(r) for r in REGS]
        off = pc - base
        if off == 0xC8028:
            u.mem_write(b, word(drv))
            rc = b
        elif off == 0xDDE18:
            assert c == len(types)
            rc = 12 + c
        elif off == 0xED8FC:
            rc = heap
            heap += ((a + 15) // 16) * 16
        elif off == 0xEE424:
            u.mem_write(a, word(8))
            rc = a
        elif off == 0xC7790:
            u.mem_write(b, word(svc))
            rc = b
        elif off == 0xBF8B0:
            rc = 0  # Per-app setup succeeds.
        elif off == 0x9C290:
            assert a == card
            entry = get(b)
            types.append(get(entry + 0x14))
            u.mem_write(card + 0x2C, word(4 * len(types)))
            rc = 0
        elif off == 0xD8F90:  # Stop after the loop.
            u.emu_stop()
            return
        elif pc in traps:
            sym = traps[pc]
            if sym == "memset":
                u.mem_write(a, bytes([b]) * c)
            elif sym in ("memcpy", "memmove"):
                u.mem_write(a, bytes(u.mem_read(b, c)))
            else:
                raise AssertionError(sym)
            return
        else:
            return
        u.reg_write(UC_ARM_REG_R0, rc)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    vm.hook_add(UC_HOOK_CODE, hook)
    for r, v in zip(REGS, [svc, ref, slot, 0]):
        vm.reg_write(r, v)
    vm.reg_write(UC_ARM_REG_SP, SP)
    vm.reg_write(UC_ARM_REG_LR, STOP | 1)

    vm.emu_start(base + 0xD8BE9, STOP, count=20000)
    assert vm.reg_read(UC_ARM_REG_PC) == base + 0xD8F90
    return types


@unittest.skipUnless(IMG.is_file() and S4.is_file(), "Prepare RM-892 radio and QCCI")
class Applications(unittest.TestCase):
    def test_mapping(self):
        vm, base, _ = guest(IMG)
        for value, label in [(2, "MF"), (5, "USIM"), (7, "ISIM")]:
            ptr = call(vm, base + 0xEB7D0, [value])
            name = ("RIL_UICCAPPTYPE_" + label + chr(0)).encode("utf-16le")
            self.assertEqual(vm.mem_read(ptr, len(name)), name)
        r = Radio(S4)
        for q, w in [
            ((), [2]),
            ((2,), [2, 5]),
            ((2, 5), [2, 5, 7]),
            ((1, 2, 3, 4, 5), [2, 3, 5, 4, 6, 7]),
        ]:
            self.assertEqual(generate(r.decode(11, 1, 47, modem(q), 1308)), w)

    def test_phone_014(self):
        r = Sim(S4)
        raw = modem((2,))
        r.kinds = generate(r.decode(11, 1, 47, raw, 1308))
        hr = r.status(error(52))
        self.assertEqual(hr, 0x80004005)
        t = Phone14("rm892")
        t.replies[1] = (1, ril_card(r.kinds))
        t.replies[2] = ril_error(hr)
        t.direct = [raw, error(52), error(3), error(3)]
        t.execute()
        self.assertEqual(t.msg.splitlines(), SCREEN)
