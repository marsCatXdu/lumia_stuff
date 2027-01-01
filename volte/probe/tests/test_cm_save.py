"""Replay a synthetic cellular profile in pinned WP8.1 ARM components.

The provisioning module, CM client and CM service have separate memories.
All RPC, key access and storage are simulated. Never run these calls on a phone.
"""

import unittest

from test_arm import REGS, word
from test_callbacks import guest
from test_cellular import CFG, TYPES, get
from test_config import NET, SERVICE, WWAN, wide
from test_publication import from_provider
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_R0,
    UC_ARM_REG_R4,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_SP,
)

KEY = wide("LQ31")


def provision(apn="ims", second=0x32CB):
    """Create a new in-memory cellular context. Model a lookup at save time."""
    u, base, traps = guest(CFG)
    ctx, key, heap = [STOP + 0x1000 * i for i in (1, 2, 3)]
    u.mem_write(key, KEY)
    records = []
    live = set()

    def hook(vm, pc, size, user):
        nonlocal heap
        if pc not in traps:
            return
        name = traps[pc]
        a, b, c, d = (vm.reg_read(r) for r in REGS)
        rc = 0
        if name == "malloc":
            assert a in (0x15C, 0x418)
            rc = heap
            live.add(heap)
            heap += 0x1000
        elif name == "free":
            if a:
                live.remove(a)
        elif name == "memcpy":
            assert c == 0x158
            vm.mem_write(a, bytes(vm.mem_read(b, c)))
            rc = a
        elif name == "memset":
            assert b == 0 and c in (0x15C, 0x2C0, 0x820)
            vm.mem_write(a, bytes(c))
            rc = a
        elif name == "memcpy_s":
            assert b == d == 0x2C0
            vm.mem_write(a, bytes(vm.mem_read(c, d)))
        elif name in ("CmGetConnectionConfig", "CmGetToUpdateConnectionConfig"):
            assert vm.mem_read(a, len(KEY)) == KEY
            assert get(vm, b) == 4 and get(vm, c) == 0x15C
            rc = 0x32CB if name == "CmGetConnectionConfig" else second
            if not rc:
                vm.mem_write(d, word(59))
        elif name == "CmAddConnectionConfig":
            assert vm.mem_read(a, len(KEY)) == KEY and c == 0x418
            records.append(("add", bytes(vm.mem_read(b, c))))
        elif name == "CmUpdateConnectionConfig":
            assert (a, b, d) == (59, 0, 0x418)
            records.append(("update", bytes(vm.mem_read(c, d))))
        else:
            raise AssertionError(name)
        vm.reg_write(UC_ARM_REG_R0, rc)

    u.hook_add(UC_HOOK_CODE, hook)
    assert call(u, base + 0x3590, [ctx, key, 0, 0]) == 0x42006
    # Only synthetic input other than a key and type 0. The CSP supplies
    # the remaining defaults, copies the APN and serializes both headers.
    u.mem_write(ctx + 0xD24, wide(apn))
    status = call(u, base + 0x37DC, [ctx, 0, 0, 0])
    assert not live
    if status:
        assert not records
        return status, None
    assert len(records) == 1
    return records[0]


def method(blob, remove=False):
    """Capture the stock client's NDR method number and argument order."""
    u, base, traps = guest(NET)
    name, src = STOP + 0x1000, STOP + 0x2000
    u.mem_write(name, KEY)
    u.mem_write(src, blob)
    for addr, sym in [(0x4630, "process"), (0x8F5C, "binding")]:
        u.mem_write(base + addr, b"\x70\x47")
        traps[base + addr] = sym
    found = []

    def hook(vm, pc, size, user):
        if pc not in traps:
            return
        sym = traps[pc]
        _a, b, c, d = (vm.reg_read(r) for r in REGS)
        rc = 0
        if sym == "process":
            rc = 1
        elif sym == "binding":
            assert b == 16
            vm.mem_write(c, word(85))
        elif sym == "NdrClientCall2":
            sp = vm.reg_read(UC_ARM_REG_SP)
            assert (c, d) == (85, name)
            if not remove:
                assert (get(vm, sp), get(vm, sp + 4)) == (src, len(blob))
            found.append(int.from_bytes(vm.mem_read(b + 6, 2), "little"))
            vm.mem_write(get(vm, sp if remove else sp + 8), word(0))
        else:
            assert sym in ("EnterCriticalSection", "LeaveCriticalSection"), sym
        vm.reg_write(UC_ARM_REG_R0, rc)

    u.hook_add(UC_HOOK_CODE, hook)
    if remove:
        assert call(u, base + 0x5EB8, [name]) == 0
    else:
        assert call(u, base + 0x5C7C, [name, src, len(blob)]) == 0
    assert len(found) == 1
    return found[0]


def persistence(op, blob):
    """Trace the RPC dispatch, then the persistence branch after acceptance.

    No authorization, provider acceptance or allocation success is inferred.
    Keep the record and mode supplied by the stub. Stop at storage boundaries.
    """
    vm, base, traps = guest(SERVICE)
    name, src, root, buf = [STOP + 0x1000 * i for i in range(1, 5)]
    vm.mem_write(name, KEY)
    vm.mem_write(src, blob)
    dispatch = get(vm, base + 0x23F0 + op * 4)
    assert dispatch == base + 0x1A02D
    modes = []
    writes = []

    def hook(u, pc, size, data):
        if pc != base + 0x13B10 and pc not in traps and pc != base + 0x61A0:
            return
        a, b, c, d = (u.reg_read(r) for r in REGS)
        sp = u.reg_read(UC_ARM_REG_SP)
        if pc == base + 0x13B10:
            assert (b, c, d) == (name, src, len(blob))
            modes.append(get(u, sp + 4))
            u.emu_stop()
            return
        if pc == base + 0x61A0:
            assert get(u, a) == 42 and b == name
            assert d == 0x182 + len(blob)
            assert bytes(u.mem_read(c + 0x182, len(blob))) == blob
            writes.append("serialize")
            u.emu_stop()
            return
        symbol = traps[pc]
        rc = 0
        if symbol == "RegOpenKeyExW":
            assert a == 0x80000002
            u.mem_write(get(u, sp), word(42))
        elif symbol == "RegDeleteKeyW":
            assert a == 42 and b == name
            writes.append("delete-key")
            rc = 2  # no existing key
        elif symbol == "??2@YAPAXI@Z":
            assert a == 0x20A + len(blob)
            rc = buf
        elif symbol == "memcpy":
            assert b == src and c == len(blob)
            u.mem_write(a, blob)
            rc = a
        else:
            raise AssertionError(symbol)
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, hook)
    for reg, val in zip(REGS, [0, name, src, len(blob)]):
        vm.reg_write(reg, val)
    vm.reg_write(UC_ARM_REG_SP, SP)
    vm.emu_start(dispatch, STOP, count=500)
    assert modes == [1]
    # Start at the post-admission branch. Frame +0x30c is argument 6.
    vm.mem_write(SP + 0x30C, word(modes[0]))
    for reg, val in [
        (UC_ARM_REG_SP, SP),
        (UC_ARM_REG_R4, name),
        (UC_ARM_REG_R7, src),
        (UC_ARM_REG_R8, root),
        (UC_ARM_REG_R9, len(blob)),
    ]:
        vm.reg_write(reg, val)
    vm.emu_start(base + 0x13FC9, base + 0x14040, count=2000)
    return writes


@unittest.skipUnless(
    all(p.is_file() for p in (CFG, NET, SERVICE, WWAN)), "Prepare 925 inputs"
)
class ProvisionTests(unittest.TestCase):
    def test_defaults(self):
        action, blob = provision()
        self.assertEqual(action, "add")
        self.assertEqual(blob[:4], word(4))
        self.assertEqual(blob[0x104:0x114], TYPES[0])
        self.assertEqual(blob[0x154:0x164], word(0x2C0) + word(2) + word(0) + word(1))
        self.assertEqual(blob[0x164:0x16C], wide("ims"))
        self.assertEqual(from_provider(0, blob[0x158:]), from_provider(0))

    def test_conflict_at_save(self):
        self.assertEqual(provision(second=0)[0], "update")
        self.assertEqual(provision(second=5), (0x8000FFFF, None))

    def test_add_reaches_storage(self):
        _, blob = provision()
        op = method(blob)
        self.assertEqual(op, 4)
        self.assertEqual(persistence(op, blob), ["delete-key", "serialize"])

    def test_remove_by_name(self):
        # No configuration buffer is sent on the delete path.
        self.assertEqual(method(bytes(4), remove=True), 6)

    def test_pending_wait_argument(self):
        # Execute just the timeout data flow. No actual session, event or RPC.
        import unicorn.arm_const as arm

        for first in (True, False):
            u, base, _ = guest(NET)
            session, candidate = STOP + 0x1000, STOP + 0x2000
            u.reg_write(UC_ARM_REG_SP, SP)

            def step(a, b, u=u, base=base):
                u.emu_start(base + a + 1, base + b, count=12)
                self.assertEqual(u.reg_read(arm.UC_ARM_REG_PC), base + b)

            u.reg_write(UC_ARM_REG_R4, session)
            u.reg_write(UC_ARM_REG_R8, 15000)
            step(0x559A, 0x559E)
            self.assertEqual(get(u, session + 0x14), 15000)
            u.reg_write(arm.UC_ARM_REG_R5, session)
            if first:
                step(0x3BF8, 0x3C00)
            else:
                step(0x3D92, 0x3D9C)
            self.assertEqual(u.reg_read(arm.UC_ARM_REG_R3), 15000)
            u.reg_write(arm.UC_ARM_REG_R6, u.reg_read(arm.UC_ARM_REG_R3))
            u.reg_write(arm.UC_ARM_REG_R5, candidate)
            step(0x8B46, 0x8B48)
            self.assertEqual(get(u, candidate + 0x10), 15000)
            step(0x83F6, 0x83F8)
            self.assertEqual(u.reg_read(arm.UC_ARM_REG_R1), 15000)
