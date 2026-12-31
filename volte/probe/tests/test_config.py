"""Exercise the pinned WP8.1 configuration layouts with synthetic fields.

The provider, server serializer and client run in independent ARM VMs.
Their object lookup, provider dispatch and RPC boundaries are modeled.
"""

import unittest

from test_arm import REGS, word
from test_callbacks import NET, guest
from test_mapping import IMS, INTERNET, UT
from test_routes import NORMAL
from test_stock import ROOT
from test_wms import STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

SERVICE = ROOT / "inputs/925sg/CmService.dll"
WWAN = ROOT / "inputs/925sg/CmCspWwan.dll"


def wide(name):
    return (name + "\0").encode("utf-16le")


def generic(vm, name, a, b, c, d):
    if name == "memset":
        assert b == 0 and c == 0x2C0
        vm.mem_write(a, bytes(c))
        return a
    if name == "memcpy_s":
        assert b == d == 10
        vm.mem_write(a, bytes(vm.mem_read(c, d)))
        return 0
    if name == "memcpy":
        assert c == 0x154
        vm.mem_write(a, bytes(vm.mem_read(b, c)))
        return a
    assert name in ("EnterCriticalSection", "LeaveCriticalSection"), name
    return 0


def provider(guid, apn):
    vm, base, traps = guest(WWAN)
    data, record, length = STOP + 0x1000, STOP + 0x2000, STOP + 0x3000
    vm.mem_write(data + 0xC, wide(apn))
    vm.mem_write(data + 0x4FC, guid.bytes_le)
    vm.mem_write(length, word(0x2C0))

    def hook(u, pc, size, ctx):
        if pc in traps:
            u.reg_write(
                UC_ARM_REG_R0, generic(u, traps[pc], *(u.reg_read(r) for r in REGS))
            )

    vm.hook_add(UC_HOOK_CODE, hook)
    assert call(vm, base + 0x201D4, [data, record, length, 0]) == 0
    result = bytes(vm.mem_read(record, 0x2C0))
    assert result[:4] == word(2)
    expected = wide(apn[:63])
    assert result[0xC : 0xC + len(expected)] == expected
    assert result[0x2A4:0x2B4] == guid.bytes_le
    return result


def server(blob, kind=bytes(16)):
    u, base, traps = guest(SERVICE)
    obj, dst, length, row, table = [STOP + 0x1000 * i for i in range(1, 6)]
    u.mem_write(obj + 0x224, b"\1")
    u.mem_write(obj + 0x21C, word(len(blob)))
    u.mem_write(obj + 0x228, word(row))
    u.mem_write(obj + 0xC8, word(4) + wide(NORMAL))
    u.mem_write(obj + 0x1CC, kind)
    u.mem_write(row + 0x1B4, word(table))
    addr = STOP + 0xF000
    u.mem_write(addr, b"\x70\x47")
    u.mem_write(table + 0x94, word(addr | 1))
    u.mem_write(length, word(0x418))
    u.mem_write(dst, word(4))

    def hook(vm, pc, size, ctx):
        if pc not in traps and pc != addr:
            return
        a, b, c, d = (vm.reg_read(r) for r in REGS)
        if pc == addr:
            assert (
                a == row + 32
                and b == dst + 0x158
                and vm.mem_read(c, 4) == word(len(blob))
            )
            vm.mem_write(b, blob)
            rc = 0
        else:
            rc = generic(vm, traps[pc], a, b, c, d)
        vm.reg_write(UC_ARM_REG_R0, rc)

    u.hook_add(UC_HOOK_CODE, hook)
    assert call(u, base + 0xCC00, [obj, dst, length, 0]) == 0
    assert u.mem_read(length, 4) == word(0x418)
    return bytes(u.mem_read(dst, 0x418))


def client(blob, status):
    vm, base, traps = guest(NET)
    name, dst, length = [STOP + i * 0x1000 for i in range(1, 4)]
    vm.mem_write(name, wide(NORMAL))
    vm.mem_write(dst, word(4))
    vm.mem_write(length, word(0x418))
    for addr, sym in [(0x4630, "process"), (0x8F5C, "binding")]:
        vm.mem_write(base + addr, b"\x70\x47")
        traps[base + addr] = sym
    methods = []

    def get(p):
        return int.from_bytes(vm.mem_read(p, 4), "little")

    def stub(u, pc, size, data):
        if pc not in traps:
            return
        sym = traps[pc]
        a, b, c, d = (u.reg_read(r) for r in REGS)
        rc = 0
        if sym == "process":
            rc = 1
        elif sym == "binding":
            assert b == 0x100
            u.mem_write(c, word(85))
        elif sym == "NdrClientCall2":
            assert c == 85 and d == name
            methods.append(b - a)
            sp = u.reg_read(UC_ARM_REG_SP)
            assert get(sp) == dst and get(sp + 4) == length and get(dst) == 4
            assert get(length) == get(get(sp + 8)) == 0x418
            u.mem_write(get(sp + 12), word(status))
            if not status:
                u.mem_write(dst, blob)
                u.mem_write(get(sp + 8), word(len(blob)))
        else:
            assert sym in ("EnterCriticalSection", "LeaveCriticalSection"), sym
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, stub)
    assert call(vm, base + 0x5D1C, [name, dst, length]) == status
    assert methods == [0xC2] and get(length) == 0x418
    return bytes(vm.mem_read(dst, get(length)))


READY = all(p.is_file() for p in (NET, WWAN, SERVICE))


@unittest.skipUnless(READY, "Prepare RM-892 cellular provider and Connection Manager")
class ConfigTests(unittest.TestCase):
    def test_layout(self):
        for guid in (INTERNET, IMS, UT):
            raw = server(provider(guid, "ims"))
            self.assertEqual(raw[:4], word(4))
            self.assertEqual(raw[0x154:0x15C], word(0x2C0) + word(2))
            self.assertEqual(raw[0x164:0x16C], wide("ims"))
            self.assertEqual(raw[0x3FC:0x40C], guid.bytes_le)
            self.assertEqual(client(raw, 0), raw)

    def test_truncated(self):
        # This fixed-size field cannot distinguish these inputs.
        prefix = "x" * 63
        self.assertEqual(
            provider(INTERNET, prefix), provider(INTERNET, prefix + ".test")
        )

    def test_unavailable(self):
        self.assertEqual(client(None, 13003), word(4) + bytes(0x414))
