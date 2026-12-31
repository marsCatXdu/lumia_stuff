"""WP8.1 cellular-only enumeration using three pinned ARM components.

The client's RPC boundary and the CSP's calls into the client are modeled.
The service sees only a synthetic list and memory-only synchronization.
"""

import struct
import unittest
import uuid

from test_arm import REGS, word
from test_callbacks import guest
from test_config import NET, SERVICE, WWAN, wide
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

CFG = ROOT / "inputs/925sg/CfgSPCellular.dll"
TYPES = [
    uuid.UUID(g).bytes_le
    for g in [
        "a05dc613-e393-40ad-aa89-ccce04277cd9",
        "274ad55a-4a70-4e35-93b3-ae2d2e6727fc",
        "6de4c04b-b74e-47fa-99e5-8f2097c06a92",
        "2378e547-8312-46a5-905e-5c581e92693b",
    ]
]


def get(u, p):
    return int.from_bytes(u.mem_read(p, 4), "little")


def service(kind, rows, capacity=0x8C):
    # The real server checks presence, matches a provider GUID, then writes
    # the name array. Stop short of any communication with a Windows host.
    assert len(rows) <= 8 and 0x8C <= capacity <= 0x2000
    vm, base, traps = guest(SERVICE)
    root, ref, buf, length, arr, records = [
        STOP + 0x1000 * i for i in (1, 2, 3, 5, 6, 9)
    ]
    vm.mem_write(ref, kind)
    vm.mem_write(buf, word(4))
    vm.mem_write(length, word(capacity))
    head = root + 0x28
    prev = head
    for i, (tag, name, visible) in enumerate(rows):
        node = arr + i * 16
        data = records + i * 0x300
        vm.mem_write(prev, word(node))
        vm.mem_write(node + 8, word(data))
        vm.mem_write(data + 0x224, bytes([visible]))
        vm.mem_write(data + 0x44, wide(name))
        vm.mem_write(data + 0x1CC, tag)
        prev = node
    vm.mem_write(prev, word(head))

    def hook(u, pc, size, ctx):
        if pc not in traps:
            return
        sym = traps[pc]
        a, b, c, _d = (u.reg_read(r) for r in REGS)
        if sym == "memcmp":
            assert c == 16 and a == ref
            rc = int(u.mem_read(a, 16) != u.mem_read(b, 16))
        else:
            assert sym in ("EnterCriticalSection", "LeaveCriticalSection"), sym
            rc = 0
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, hook)
    rc = call(vm, base + 0x14C10, [root, ref, buf, length])
    n = get(vm, length)
    return rc, n, bytes(vm.mem_read(buf, capacity))


def wrapper(kind, rows, cap):
    vm, base, traps = guest(NET)
    dst, length = STOP + 0x1000, STOP + 0x4000
    vm.mem_write(dst, word(4))
    vm.mem_write(length, word(cap))
    for off, sym in [(0x4630, "process"), (0x8F5C, "binding")]:
        vm.mem_write(base + off, b"\x70\x47")
        traps[base + off] = sym
    events = []

    def hook(u, pc, size, ctx):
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
            assert c == 85 and u.mem_read(d, 16) == kind and b - a == 0x14E
            sp = u.reg_read(UC_ARM_REG_SP)
            assert (
                get(u, sp) == 16
                and get(u, sp + 4) == dst
                and get(u, sp + 8) == length
                and get(u, dst) == 4
            )
            assert get(u, length) == get(u, get(u, sp + 12)) == cap
            status, n, payload = service(kind, rows, cap)
            events.append(status)
            u.mem_write(dst, payload)
            u.mem_write(get(u, sp + 12), word(n))
            u.mem_write(get(u, sp + 16), word(status))
        else:
            assert sym in ("EnterCriticalSection", "LeaveCriticalSection"), sym
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, hook)
    vm.mem_write(SP, word(dst) + word(length))
    rc = call(vm, base + 0x5FB8, struct.unpack("<4I", kind))
    assert events == [rc]
    return rc, get(vm, length), bytes(vm.mem_read(dst, cap))


def consumer(kind, rows):
    vm, base, traps = guest(CFG)
    result, length, buf = STOP + 0x1000, STOP + 0x2000, STOP + 0x3000
    trace = []

    def hook(u, pc, size, ctx):
        if pc not in traps:
            return
        sym = traps[pc]
        a, b, c, d = (u.reg_read(r) for r in REGS)
        if sym == "CmEnumConnectionsConfigByType":
            assert struct.pack("<4I", a, b, c, d) == kind
            sp = u.reg_read(UC_ARM_REG_SP)
            dst = get(u, sp)
            sizep = get(u, sp + 4)
            cap = get(u, sizep)
            assert get(u, dst) == 4
            trace.append(cap)
            rc, n, payload = wrapper(kind, rows, cap)
            u.mem_write(dst, payload)
            u.mem_write(sizep, word(n))
        elif sym == "free":
            rc = 0
        elif sym == "malloc":
            assert a <= 0x2000 and len(trace) < 2
            rc = buf
        else:
            raise AssertionError(sym)
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, hook)
    vm.mem_write(SP, word(result) + word(length))
    rc = call(vm, base + 0x264C, struct.unpack("<4I", kind))
    return (
        rc,
        trace,
        get(vm, length),
        bytes(vm.mem_read(get(vm, result), get(vm, length))),
    )


READY_ENUM = all(f.is_file() for f in (NET, SERVICE, CFG, WWAN))


@unittest.skipUnless(
    READY_ENUM, "Prepare RM-892 Connection Manager and cellular modules"
)
class CellularTests(unittest.TestCase):
    def test_types(self):
        vm, base, _ = guest(CFG)
        self.assertEqual(vm.mem_read(base + 0x60A0, 64), b"".join(TYPES))
        for kind in TYPES:
            self.assertIn(kind, WWAN.read_bytes())

    def test_provider_filter(self):
        for i, kind in enumerate(TYPES):
            rows = [
                (kind, "first", 1),
                (kind, "skipped", 0),
                (TYPES[(i + 1) % 4], "other", 1),
                (kind, "second", 1),
            ]
            rc, trace, n, buf = consumer(kind, rows)
            self.assertEqual((rc, trace, n), (0, [140, 270], 270))
            self.assertEqual(buf[:8], word(4) + word(2))
            for j, text in enumerate(("first", "second")):
                pos = 8 + j * 130
                self.assertEqual(buf[pos : pos + len(wide(text))], wide(text))

    def test_fixed_buffer(self):
        rows = [(TYPES[0], "x" * 64, 1)]
        for i in (0, 1):
            rc, size, buf = wrapper(TYPES[i], rows, 4172)
            self.assertEqual((rc, size), (0, 4172))
            self.assertEqual(buf[:8], word(4) + word(1 - i))
            if i == 0:
                self.assertEqual(buf[8:138], wide("x" * 64))
