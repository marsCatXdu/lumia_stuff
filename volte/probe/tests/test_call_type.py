"""Decode VOICE examples and execute the call constructors and update routines."""

import struct
import unittest

from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_ril import S4, S800, Radio
from test_status import OK
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0


def project(path, info):
    # Synthetic, already decoded incoming record. No indication dispatch,
    # dialer, other calls, actual synchronization or Windows notifications.
    assert len(info) == 28
    s4 = path == S4
    vm, base, traps = guest(path.with_name("WMRil.dll"))
    obj, ref, src, svc, heap = [STOP + i for i in (0x1000, 0x400, 0x500, 0x700, 0x4000)]
    vm.mem_write(ref, word(obj))
    vm.mem_write(src, info)
    vm.mem_write(SP, word(0) + word(0) + word(svc) + word(0))
    for off in (0x1DD640, 0x1E0080) if s4 else (0x268298,):
        vm.mem_write(base + off, word(0))

    def get(a):
        return int.from_bytes(vm.mem_read(a, 4), "little")

    def hook(u, pc, size, ctx):
        nonlocal heap
        a, b, c, _ = [u.reg_read(r) for r in REGS]
        off = pc - base
        if off == (0xED8FC if s4 else 0x12C3BC):
            rc = heap
            heap += ((a + 15) // 16) * 16
            assert heap < SP - 4096
        elif s4 and off == 0xEE424:
            u.mem_write(a, word(8))
            rc = a
        elif pc in traps:
            sym = traps[pc]
            if sym in (
                "InitializeCriticalSection",
                "EnterCriticalSection",
                "LeaveCriticalSection",
                "DeleteCriticalSection",
            ):
                return
            if sym == "memset":
                u.mem_write(a, bytes([b]) * c)
            elif sym in ("memcpy", "memmove"):
                u.mem_write(a, bytes(u.mem_read(b, c)))
            elif sym in ("strncmp", "_strnicmp"):
                u.reg_write(UC_ARM_REG_R0, 1)
            else:
                raise AssertionError(sym)
            return
        else:
            return
        u.reg_write(UC_ARM_REG_R0, rc)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    vm.hook_add(UC_HOOK_CODE, hook)

    call(vm, base + (0xE5650 if s4 else 0x12367C), [obj, get(src), get(src + 12), 0])
    ril = obj + (0x14 if s4 else 0x18)
    assert get(ril) == (0x65C if s4 else 0x920)
    assert get(ril + 4) & 16 and get(ril + 24) == 1
    vm.mem_write(obj + 4, word(100))  # Preserve the object across reference release.
    call(vm, base + (0x9692C if s4 else 0xC3F20), [svc, src, ref, 0])
    assert get(ril + 4) & 16
    return (
        get(obj + (0xCF8 if s4 else 0x14E4)),
        get(obj + (0xCD0 if s4 else 0x13B8)),
        get(ril + 24),
    )


@unittest.skipUnless(
    all(p.is_file() and p.with_name("WMRil.dll").is_file() for p in (S4, S800)),
    "Prepare both factory inputs",
)
class CallProjection(unittest.TestCase):
    def test_call_types(self):
        for path in (S4, S800):
            r = Radio(path)
            for kind, mode in [(0, 2), (0, 4), (2, 4), (2, 7)]:
                with self.subTest(phone=path.name, kind=kind, mode=mode):
                    row = bytes([1, 3, kind, 2, mode, 0, 0])
                    array = bytes([1]) + row
                    # Decode both forms with the corresponding factory IDL.
                    ind = r.decode(
                        9, 2, 0x2E, tlv(1, array), 6560 if path == S4 else 16896
                    )
                    rsp = r.decode(
                        9, 1, 0x2F, OK + tlv(16, array), 7608 if path == S4 else 12984
                    )
                    self.assertEqual(ind[:32], word(1) + struct.pack("<7I", *row))
                    self.assertEqual(rsp[:44], bytes(8) + word(1) + ind[:32])
                    typ = 8 if path == S800 and kind == 2 else 1
                    self.assertEqual(project(path, ind[4:32]), (kind, mode, typ))
