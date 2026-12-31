"""RM-892 PLAT declarations and isolated MBB channel allocation in Thumb VMs.

No modem or kernel I/O. Synthetic endpoint records are deliberately reordered.
"""

import gzip
import hashlib
import json
import struct
import unittest

from test_arm import REGS, word
from test_callbacks import guest
from test_idl import MBB
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

DSDT = MBB.with_name("DSDT.aml")
MBB_REG = MBB.with_name("Nokia.QC8960.mbb.reg")
IP = MBB.with_name("IPHLPAPI.DLL")
ADAPTER = 0x70000000
HEAP = STOP + 0x1000


def pinned(path):
    pin = json.loads((MBB.parents[2] / "replay/inputs.json").read_text())
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == pin["925sg/" + path.name]["sha256"]
    return data


def get(u, p):
    return int.from_bytes(u.mem_read(p, 4), "little")


class Channels:
    def __init__(self):
        u, self.base, self.imports = guest(MBB)
        self.u = u
        self.control = []
        self.data = []
        self.locked = False
        self.adapt = [ADAPTER + i * 0x10000 for i in range(5)]
        u.mem_map(ADAPTER, 0x50000)
        u.mem_write(self.base + 0x42170, word(STOP + 0x9000))
        u.mem_write(self.base + 0x45D00, word(0))
        for a in self.adapt:
            u.mem_write(a + 0x8870, word(0xFFFFFFFF))
        u.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, u, pc, size, ctx):
        off = pc - self.base
        a, b, c, d = [u.reg_read(k) for k in REGS]
        ret = 0
        if pc in self.imports:
            name = self.imports[pc]
            if name == "KeAcquireSpinLockRaiseToDpc":
                assert not self.locked and a == self.base + 0x454E8
                self.locked = True
            elif name == "KeReleaseSpinLock":
                assert self.locked and a == self.base + 0x454E8
                self.locked = False
            elif name == "KeSetEvent":
                assert a == self.adapter + 0x8E44 and b == c == 0
            elif name == "ExAllocatePoolWithTag":
                assert b == len(self.ids) * 20
                ret = HEAP
            elif name == "ExFreePoolWithTag":
                assert a == HEAP
            else:
                raise AssertionError(name)
        elif off == 0x32C8C:  # The factory instance selector asks for count then list.
            if b:
                assert b == HEAP and get(u, c) == len(self.ids)
                records = b"".join(
                    bytes([1, 1, i, 0]) + word(i + 200) + bytes(12) for i in self.ids
                )
                u.mem_write(b, records)
                u.mem_write(c, word(len(self.ids)))
            u.mem_write(d, word(len(self.ids)))
        elif off == 0x323A0:  # Replace client initialization.
            sid = get(u, a + 8)
            assert b == self.adapter
            inst = u.mem_read(d + 2, 1)[0]
            assert get(u, d + 4) == inst + 200
            self.control.append((sid, inst))
            u.mem_write(c, word(0x1000 + len(self.control)))
        elif off == 0x32E44:  # Replace indication handler registration.
            assert a == 0x1000 + len(self.control)
        elif off == 0x63BC:  # Stop before the later QMUX operation.
            assert a == self.adapter
            self.complete = True
            u.emu_stop()
            return
        elif off == 0x8884:  # Capture DMUX open parameters without opening it.
            assert a == self.adapter and get(u, b + 12) == a
            self.data.append((get(u, b), get(u, b + 4)))
            u.emu_stop()
            return
        else:
            return
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def alloc(self, i):
        p = self.adapt[i]
        result = call(self.u, self.base + 0x838C, [p])
        assert not self.locked
        return result, get(self.u, p + 0x8870)

    def release(self, i):
        rc = call(self.u, self.base + 0x846C, [self.adapt[i]])
        assert not self.locked
        return rc

    def start(self, i, ids=(21, 18, 16, 20, 19, 17)):
        u = self.u
        self.adapter = self.adapt[i]
        self.control = []
        self.data = []
        self.ids = ids
        self.complete = False
        for off, end in ((0x6A88, 0x63BC), (0x8BB8, 0x8884)):
            u.reg_write(UC_ARM_REG_R0, self.adapter)
            u.reg_write(UC_ARM_REG_SP, SP)
            u.reg_write(UC_ARM_REG_LR, STOP | 1)
            u.emu_start(self.base + off + 1, STOP, count=40000)
            if not self.complete:
                assert u.reg_read(UC_ARM_REG_PC) == STOP
                break
            assert u.reg_read(UC_ARM_REG_PC) == self.base + end
        return self.control, self.data


@unittest.skipUnless(
    DSDT.is_file() and MBB_REG.is_file(), "Prepare RM-892 platform inputs"
)
class Factory(unittest.TestCase):
    def test_nodes(self):
        raw = pinned(DSDT)
        self.assertEqual(raw[:4], b"DSDT")
        self.assertEqual(len(raw), struct.unpack_from("<I", raw, 4)[0])
        self.assertEqual(sum(raw) % 256, 0)
        self.assertEqual(raw.count(b"QCOM2072"), 4)
        for i, uid in enumerate([b"\0", b"\1", b"\x0a\x02", b"\x0a\x03"]):
            # AML DeviceOp with a one-byte package length and Name objects.
            body = f"MBB{i}".encode() + b"\x08_HID\x0dQCOM2072\0\x08_UID" + uid
            self.assertEqual(raw.count(b"\x5b\x82" + bytes([len(body) + 1]) + body), 1)
        reg = gzip.decompress(pinned(MBB_REG)).decode("utf16")
        for item in [
            r"Descriptors\ACPI\QCOM2072]",
            '"Configuration"="wwan.ndi"',
            '"Service"="mbb"',
            '"*IfType"=dword:000000F4',
            r"drivers\qcmbb8960.sys",
        ]:
            self.assertIn(item, reg)


@unittest.skipUnless(MBB.is_file(), "Prepare RM-892 driver")
class ChannelTests(unittest.TestCase):
    def test_limits(self):
        t = Channels()
        for i in range(4):
            self.assertEqual(t.alloc(i), (0, i))
            control, data = t.start(i)
            self.assertEqual(control, [(sid, 16 + i) for sid in (1, 2, 3, 5, 1, 11, 9)])
            self.assertEqual(data, [(2, i)])
        self.assertEqual(t.alloc(4), (0xC0000001, 0xFFFFFFFF))
        self.assertEqual(t.release(2), 0)
        self.assertEqual(t.alloc(4), (0, 2))
        self.assertEqual(t.start(4)[1], [(2, 2)])

    def test_missing_instance(self):
        t = Channels()
        self.assertEqual(t.alloc(0), (0, 0))
        self.assertEqual(t.start(0, (21, 20, 18, 17, 19)), ([], []))
        self.assertFalse(t.complete)


@unittest.skipUnless(IP.is_file(), "Prepare RM-892 IP Helper")
class IpHelperTests(unittest.TestCase):
    def test_table_sizes(self):
        # The row sizes in the ARM headers must agree with the DLL.
        import pefile

        pe = pefile.PE(data=pinned(IP))
        exp = {e.name: e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols}
        self.assertEqual(exp[b"GetIfTable2"], 0x848D)
        self.assertEqual(exp[b"GetIpForwardTable2"], 0x4BCD)
        self.assertIn(b"FreeMibTable", exp)
        # Run the allocator size calculation with two synthetic rows,
        # ending immediately before each call to the heap allocator.
        import unicorn.arm_const as arm

        for start, end, reg, count, size in [
            (0x86BE, 0x86CA, arm.UC_ARM_REG_R5, 2, 1352 * 2 + 12),
            (0x8026, 0x8032, arm.UC_ARM_REG_R4, 2, 104 * 2 + 8),
        ]:
            u, base, _ = guest(IP)
            u.reg_write(reg, count)
            u.emu_start(base + start + 1, base + end, count=9)
            self.assertEqual(u.reg_read(UC_ARM_REG_PC), base + end)
            self.assertEqual(u.reg_read(UC_ARM_REG_R0), size)

    def test_stack_layout(self):
        # Run GetIfStackTable's copy loop on two synthetic upper/lower pairs.
        # Its heap allocation is padded, so check the actual output bytes.
        import pefile
        from unicorn.arm_const import UC_ARM_REG_R6

        pe = pefile.PE(data=pinned(IP))
        exp = {e.name: e.address for e in pe.DIRECTORY_ENTRY_EXPORT.symbols}
        self.assertEqual(exp[b"GetIfStackTable"], 0x8B3D)
        u, base, _ = guest(IP)
        pairs = struct.pack("<4I", 62, 42, 63, 55)
        u.mem_write(HEAP, pairs)
        u.mem_write(SP + 0x28, word(2) + word(HEAP))
        u.reg_write(UC_ARM_REG_SP, SP)
        u.reg_write(UC_ARM_REG_R6, HEAP + 256)
        u.emu_start(base + 0x8B95, base + 0x8BBC, count=48)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), base + 0x8BBC)
        self.assertEqual(u.mem_read(HEAP + 256, 20), word(2) + pairs)
