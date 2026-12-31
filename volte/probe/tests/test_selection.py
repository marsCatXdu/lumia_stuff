"""Validate the key fields with the RM-892 helper, with no host I/O."""

import unittest

from test_arm import REGS, word
from test_callbacks import NET, OEM, guest
from test_routes import CELL, NORMAL, WIFI, record
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP


def classify(kind, status):
    vm, base, traps = guest(OEM)
    # Begin at the record setup after the acquisition code. No connection
    # operations run here. Stop before the configuration or cleanup call.
    vm.reg_write(UC_ARM_REG_SP, SP)
    vm.mem_write(SP, word(84))
    path = []

    def stub(u, pc, size, data):
        if pc in (base + 0x139C, base + 0x1336):
            if pc == base + 0x1336:
                buf = u.reg_read(UC_ARM_REG_R0)
                name = (NORMAL + "\0").encode("utf-16le")
                assert buf == SP + 0x34 and u.mem_read(buf, len(name)) == name
                path.append("name")
            else:
                path.append("skip")
            u.emu_stop()
            return
        if pc not in traps:
            return
        sym = traps[pc]
        a, b, c, d = (u.reg_read(r) for r in REGS)
        if sym == "CmGetConnectionDetailsByHandleWithDetailsLevel":
            assert a == 84 and d == 1 and b == SP + 0x30
            assert vm.mem_read(b, 4) == word(4) and vm.mem_read(c, 4) == word(1000)
            path.append("details")
            u.mem_write(b, record(NORMAL, kind))
            result = status
        elif sym == "memcmp":
            assert a == SP + 0x30 + 0x318 and c == 16 and u.mem_read(b, c) == CELL
            path.append("type")
            result = int(u.mem_read(a, c) != u.mem_read(b, c))
        elif sym == "??3@YAXPAX@Z":
            assert a == 0
            result = 0
        elif sym == "??2@YAPAXI@Z":
            assert a == 0x418
            result = STOP + 0x9800
        else:
            raise AssertionError(sym)
        u.reg_write(UC_ARM_REG_R0, result)

    vm.hook_add(UC_HOOK_CODE, stub)
    vm.emu_start(base + 0x12E3, STOP, count=300)
    return path


@unittest.skipUnless(OEM.is_file(), "Prepare RM-892 CmOemUtil.dll")
class SelectionTests(unittest.TestCase):
    def test_record(self):
        self.assertEqual(classify(CELL, 0), ["details", "type", "name"])
        self.assertEqual(classify(WIFI, 0), ["details", "type", "skip"])
        self.assertEqual(classify(CELL, 5), ["details", "skip"])


def details(entry, level, result):
    # Run both CmNet exports with only process state, handle resolution
    # and the RPC boundary modeled. The CM server never runs in this test.
    vm, base, traps = guest(NET)
    handle, ref, label, length, dst = [STOP + i * 0x100 for i in range(1, 6)]
    direct = entry == 0x63CC
    vm.mem_write(handle, word(83))
    vm.mem_write(ref + 4, word(2))
    vm.mem_write(label, ("Internet\0").encode("utf-16le"))
    vm.mem_write(length, word(1000))
    vm.mem_write(dst, word(4))
    for addr, sym in [
        (0x4630, "process"),
        (0x8C78, "lookup"),
        (0x45BC, "reference"),
        (0x8F5C, "binding"),
    ]:
        vm.mem_write(base + addr, b"\x70\x47")
        traps[base + addr] = sym

    def get(p):
        return int.from_bytes(vm.mem_read(p, 4), "little")

    methods = []

    def stub(u, pc, size, data):
        if pc not in traps:
            return
        sym = traps[pc]
        a, b, c, d = (u.reg_read(r) for r in REGS)
        rc = 0
        if sym == "process":
            rc = 1
        elif sym in ("lookup", "reference"):
            assert b == 84 and not direct
            rc = handle if sym == "lookup" else ref
        elif sym == "binding":
            assert b == 256
            u.mem_write(c, word(85))
        elif sym == "NdrClientCall2":
            assert c == 85 and d == (label if direct else 83)
            methods.append(b - a)
            sp = u.reg_read(UC_ARM_REG_SP)
            assert get(sp) == dst and get(sp + 4) == length and get(dst) == 4
            assert get(length) == get(get(sp + 8)) == 1000
            if not direct:
                assert get(sp + 12) == level
            u.mem_write(get(sp + (12 if direct else 16)), word(result))
            if not result:
                u.mem_write(dst, record(NORMAL, CELL))
                u.mem_write(get(sp + 8), word(0x328))
        else:
            assert sym in ("EnterCriticalSection", "LeaveCriticalSection"), sym
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, stub)
    args = [label if direct else 84, dst, length]
    if entry == 0x6308:
        args.append(level)
    rc = call(vm, base + entry, args)
    assert methods == [0x288 if direct else 0x238]
    if not result:
        assert vm.mem_read(dst, 0x328) == record(NORMAL, CELL)[:0x328]
    return rc, get(length)


@unittest.skipUnless(NET.is_file(), "Prepare RM-892 CmNet.dll")
class WindowsDetailTests(unittest.TestCase):
    def test_wrappers(self):
        for entry, level in [(0x6308, 1), (0x6308, 0), (0x62F8, 0), (0x63CC, None)]:
            with self.subTest(entry=entry, level=level):
                self.assertEqual(details(entry, level, 0), (0, 0x328))
                self.assertEqual(details(entry, level, 13012), (13012, 1000))
