"""WP8.1 IP Helper row builder fed by synthetic in-memory network state."""

import unittest

import pefile
from test_arm import REGS, word
from test_callbacks import guest
from test_channels import HEAP, IP, get, pinned
from test_socket_order import DLL, IPT, LOWER, Q_PATH, Original
from test_wms import SP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_SP,
)


def ipv4_table():
    u, base, _ = guest(IP)
    rows = LOWER[::-1]
    # Confirm both the size calculation and address of the second row.
    u.reg_write(UC_ARM_REG_R6, len(rows))
    u.emu_start(base + 0xD9C1, base + 0xD9CA, count=8)
    assert u.reg_read(UC_ARM_REG_PC) == base + 0xD9CA
    assert u.reg_read(UC_ARM_REG_R0) == len(rows) * 168 + 12
    u.reg_write(UC_ARM_REG_R6, 1)
    u.reg_write(UC_ARM_REG_R5, HEAP)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.emu_start(base + 0xD9F7, base + 0xDA06, count=9)
    assert u.reg_read(UC_ARM_REG_PC) == base + 0xDA06
    assert get(u, SP + 0x30) == HEAP + 8 + 168

    # Run the stock row conversion. Only the OS index lookup is modeled.
    key, config, state, caps = (HEAP + 0x1000 + i * 256 for i in range(4))

    def index(vm, pc, size, ctx):
        a, b = (vm.reg_read(r) for r in REGS[:2])
        assert a == dst + 8 and b == dst + 16 and get(vm, a) == idx * 10
        vm.mem_write(b, word(idx))
        vm.reg_write(UC_ARM_REG_R0, 0)
        vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))

    u.hook_add(UC_HOOK_CODE, index, begin=base + 0x5258, end=base + 0x5258)
    u.mem_write(HEAP, word(len(rows)))
    for j, idx in enumerate(rows):
        dst = HEAP + 8 + j * 168
        u.mem_write(key, word(idx * 10) + word(0))
        u.mem_write(state + 16, word(1 if idx == 55 else 0))
        u.mem_write(SP, word(state) + word(caps))
        call(u, base + 0x4DC4, [2, dst, key, config])
        assert get(u, dst) == 2 and get(u, dst + 16) == idx
        assert get(u, dst + 156) == int(idx == 55)
    return bytes(u.mem_read(HEAP, 8 + len(rows) * 168))


@unittest.skipUnless(IP.is_file(), "Prepare RM-892 IP Helper")
class IpInterfaceTests(unittest.TestCase):
    def test_layout(self):
        pe = pefile.PE(data=pinned(IP))
        exp = {e.name: e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols}
        self.assertEqual(exp[b"GetIpInterfaceTable"], 0xD8E1)
        self.assertEqual(len(ipv4_table()), 680)

    @unittest.skipUnless(
        DLL.is_file() and Q_PATH.is_file(), "Prepare 925 client inputs"
    )
    def test_original_rows_and_client(self):
        t = Original()
        t.u.mem_write(IPT, ipv4_table())
        t.execute()
        self.assertEqual(t.exit, 0, t.msg)
        self.assertIn("v4 OK  Map/up 4/1  I1", t.dialogs[1])
        self.assertFalse(t.driver_calls or t.sockets or t.start or t.actions())
        self.assertCountEqual(t.tables, t.freed)
        self.assertEqual(t.selected, [55, 42, 55, 42, 55])
