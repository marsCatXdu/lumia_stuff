"""Exercise driver-version selection in a private VM only.

This read stores its selected interface level in a shared driver object.
Do not submit it from the handset probe.
"""

import unittest

from test_arm import REGS, word
from test_callbacks import guest
from test_server import S4, S800
from test_wms import SP, STOP
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R7,
    UC_ARM_REG_SP,
)


def select(path, low, high):
    u, base, traps = guest(path)
    old = path == S4
    cmd, driver = STOP + 0x1000, STOP + 0x2000
    u.mem_write(base + (0x1DD640 if old else 0x268298), word(0))
    u.mem_write(cmd + (0x34 if old else 0x48), word(low << 16) + word(high << 16))
    if old:
        u.mem_write(cmd + 0x3C, b"\1")
    output = []

    def get(pos):
        return int.from_bytes(u.mem_read(pos, 4), "little")

    def run(vm, pc, size, data):
        off = pc - base
        if off == (0x5DBC if old else 0x1750):
            u.mem_write(u.reg_read(REGS[1]), word(driver))
            u.reg_write(UC_ARM_REG_R0, u.reg_read(REGS[1]))
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
        elif off == (0x1D8C8 if old else 0x2499A):
            # Packed reply from the stack, before its Windows buffer allocation.
            output.append((get(driver + 8), get(u.reg_read(UC_ARM_REG_R7) + 4)))
            u.emu_stop()
        elif off == (0x1D85C if old else 0x24A3C):
            output.append((get(driver + 8), None))
            u.emu_stop()
        elif pc in traps:
            assert traps[pc] in ("strncmp", "_strnicmp")
            u.reg_write(UC_ARM_REG_R0, 1)

    u.hook_add(UC_HOOK_CODE, run)
    u.reg_write(UC_ARM_REG_R0, cmd)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + (0x1D725 if old else 0x247F9), STOP, count=800)
    assert len(output) == 1
    return output[0]


@unittest.skipUnless(S4.is_file() and S800.is_file(), "Prepare factory radios")
class Versions(unittest.TestCase):
    def test_selection(self):
        for path, version in ((S4, 11), (S800, 23)):
            seen, packed = select(path, 3, 23)
            self.assertEqual(seen, version)
            self.assertEqual(packed >> 16, version)
        self.assertEqual(select(S4, 21, 23), (0, None))
        self.assertEqual(select(S800, 21, 23)[0], 23)
        self.assertEqual(select(S800, 21, 21), (0, None))
        self.assertEqual(select(S4, 3, 10)[0], 10)
