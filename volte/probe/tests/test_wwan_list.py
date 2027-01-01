"""Replay WP8.1 device list serialization and consumption in separate ARM VMs.

Only invented GUIDs, device names and in-memory Windows stubs. Neither
the guest kernel code nor provider can access any real device or socket.
"""

import struct
import unittest
import uuid

import pefile
from test_arm import REGS, word
from test_callbacks import guest
from test_cellular import get
from test_config import WWAN, wide
from test_stock import ROOT
from test_wms import STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_SP,
)

DRIVER = ROOT / "inputs/925sg/NDISUIO.SYS"
WS2 = DRIVER.with_name("WS2_32.DLL")
IP = DRIVER.with_name("IPHLPAPI.DLL")
GET_LIST = 0x12C800
IDS = [uuid.UUID("11223344-abcd-ef12-9876-0123456789a" + str(i)) for i in range(4)]


def devices(ids):
    return [wide("\\Device\\{" + str(key).upper() + "}") for key in ids]


def table(names):
    at = 4 + 8 * len(names)
    offsets = bytearray()
    lengths = bytearray()
    for name in names:
        offsets.extend(word(at))
        lengths.extend(word(len(name)))
        at += len(name)
    return word(len(names)) + bytes(offsets + lengths) + b"".join(names)


def serialize(names):
    vm, base, traps = guest(DRIVER)
    vm.reg_write(UC_ARM_REG_C1_C0_2, 0x00F00000)
    vm.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
    dev, root, irp, stack, out = [STOP + 0x1000 * i for i in (1, 2, 3, 4, 9)]
    assert len(names) <= 8
    vm.mem_write(base + 0x825C, b"\1")
    vm.mem_write(base + 0x8270, word(root))
    vm.mem_write(root, word(dev))
    vm.mem_write(base + 0x8040, word(base + 0x8040))
    head = root + 12
    nodes = [head, *(STOP + 0x5000 + i * 512 for i in range(len(names)))]
    for i, node in enumerate(nodes):
        vm.mem_write(node, word(nodes[(i + 1) % len(nodes)]) + word(nodes[i - 1]))
        if i:
            n = names[i - 1]
            vm.mem_write(node + 8, word(0xDEAFDEAD))
            vm.mem_write(node + 32, struct.pack("<HHI", len(n) - 2, len(n), node + 128))
            vm.mem_write(node + 128, n)
    vm.mem_write(irp + 0xC, word(out))
    vm.mem_write(irp + 0x60, word(stack))
    vm.mem_write(stack + 8, word(16384) + word(0) + word(GET_LIST))
    calls = []

    def hook(u, pc, size, ctx):
        if pc not in traps:
            return
        sym = traps[pc]
        a, b = [u.reg_read(r) for r in REGS[:2]]
        if sym == "IofCompleteRequest":
            assert a == irp and b == 0
        else:
            assert sym in ("KeAcquireSpinLockRaiseToDpc", "KeReleaseSpinLock"), sym
            assert a == root + 0x4C
        calls.append(sym)
        u.reg_write(UC_ARM_REG_R0, 0)

    vm.hook_add(UC_HOOK_CODE, hook)
    assert call(vm, base + 0xA134, [dev, irp, 0, 0]) == 0
    assert calls == [
        "KeAcquireSpinLockRaiseToDpc",
        "KeReleaseSpinLock",
        "IofCompleteRequest",
    ]
    assert get(vm, irp + 0x18) == 0
    return bytes(vm.mem_read(out, get(vm, irp + 0x1C)))


def consume(wire):
    vm, base, traps = guest(WWAN)
    controller, heap = STOP + 0x1000, STOP + 0x9000
    vm.mem_write(controller + 16, word(77))
    requests = []
    resolved = []

    def hook(u, pc, size, data):
        nonlocal heap
        off = pc - base
        a, b, c, d = (u.reg_read(r) for r in REGS)
        rc = 0
        if off in (0x2A000, 0x2B32C, 0x2C990):
            # Trace, request ID and power management beyond list processing.
            u.reg_write(UC_ARM_REG_R0, 0)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            return
        if pc not in traps:
            return
        name = traps[pc]
        sp = u.reg_read(UC_ARM_REG_SP)
        if name == "??_U@YAPAXI@Z":
            rc = heap
            heap += (a + 7) & ~7
            assert heap <= STOP + 0x10000
        elif name == "DeviceIoControl":
            assert (a, b, c, d) == (77, GET_LIST, 0, 0)
            assert get(u, sp + 4) == 16384 and get(u, sp + 12) == 0
            requests.append(b)
            u.mem_write(get(u, sp), wire)
            u.mem_write(get(u, sp + 8), word(len(wire)))
            rc = 1
        elif name == "memset":
            assert b == 0 and c <= 128
            u.mem_write(a, bytes(c))
            rc = a
        elif name == "memcpy":
            u.mem_write(a, bytes(u.mem_read(b, c)))
            rc = a
        elif name == "wcsncpy_s":
            assert b == 37 and d == 36
            u.mem_write(a, bytes(u.mem_read(c, 72)) + bytes(2))
        elif name == "UuidFromStringW":
            u.mem_write(
                b, uuid.UUID(bytes(u.mem_read(a, 72)).decode("utf-16le")).bytes_le
            )
        elif name == "ConvertInterfaceGuidToLuid":
            resolved.append(bytes(u.mem_read(a, 16)))
            u.mem_write(b, word(74 + len(resolved)) + word(99))
        elif name == "CreateFileW":
            dev = wide(r"\\.\Ndis")
            assert u.mem_read(a, len(dev)) == dev
            rc = 88  # mock handle, never passed to a real driver
        else:
            assert name in (
                "EnterCriticalSection",
                "LeaveCriticalSection",
                "??_V@YAXPAX@Z",
            ), name
        u.reg_write(UC_ARM_REG_R0, rc)

    vm.hook_add(UC_HOOK_CODE, hook)
    assert call(vm, base + 0x2A55C, [controller, 0, 0, 0]) == 1
    assert requests == [GET_LIST]
    count = get(vm, controller + 0x98)
    assert count == len(resolved)
    for i, key in enumerate(resolved):
        row = controller + 0xA0 + 72 * i
        assert get(vm, row + 4) == i
        assert bytes(vm.mem_read(row + 32, 16)) == key
    return resolved


@unittest.skipUnless(
    DRIVER.is_file() and WWAN.is_file(), "Prepare 925 driver and provider"
)
class ListTests(unittest.TestCase):
    def test_round_trip(self):
        for order in ([], IDS, IDS[::-1], [IDS[1], IDS[3], IDS[2], IDS[0]]):
            names = devices(order)
            data = serialize(names)
            self.assertEqual(data, table(names))
            self.assertEqual(consume(data), [key.bytes_le for key in order])

    def test_provider_merges_duplicates(self):
        data = serialize(devices([IDS[0], IDS[2], IDS[0]]))
        self.assertEqual(consume(data), [IDS[0].bytes_le, IDS[2].bytes_le])

    @unittest.skipUnless(IP.exists() and WS2.exists(), "Prepare 925 system libraries")
    def test_local_exports(self):
        for path, required in [
            (
                WS2,
                "WSAStartup WSACleanup WSAGetLastError socket closesocket bind getsockname setsockopt getsockopt",
            ),
            (
                IP,
                "GetIfTable2 GetIfStackTable GetIpForwardTable2 GetUnicastIpAddressTable ConvertInterfaceGuidToLuid FreeMibTable",
            ),
        ]:
            guest(path)  # verify the image pin
            exports = {
                e.name for e in pefile.PE(str(path)).DIRECTORY_ENTRY_EXPORT.symbols
            }
            self.assertTrue(set(required.encode().split()) <= exports)
