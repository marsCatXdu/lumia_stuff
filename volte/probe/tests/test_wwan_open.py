"""Model normal ownership contention on RM-892 in two offline ARM VMs."""

import unittest

import pefile
from test_arm import REGS, word
from test_callbacks import guest
from test_channels import HEAP, get, pinned
from test_wms import STOP, call
from test_wwan_list import DRIVER
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import UC_ARM_REG_R0

NT = DRIVER.with_name("NTDLL.DLL")


def win32(status):
    # The stock converter has no imports and needs no thread environment.
    pe = pefile.PE(data=pinned(NT))
    (entry,) = (
        e.address
        for e in pe.DIRECTORY_ENTRY_EXPORT.symbols
        if e.name == b"RtlNtStatusToDosErrorNoTeb"
    )
    vm = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    base = pe.OPTIONAL_HEADER.ImageBase
    vm.mem_map(base, pe.OPTIONAL_HEADER.SizeOfImage)
    vm.mem_write(base, pe.get_memory_mapped_image())
    vm.mem_map(STOP, 0x10000)
    return [call(vm, base + entry, [s]) for s in status]


@unittest.skipUnless(DRIVER.exists() and NT.exists(), "Prepare RM-892 inputs")
class OpenTests(unittest.TestCase):
    def test_existing_owner(self):
        vm, base, traps = guest(DRIVER)
        dev, irp, root = HEAP, HEAP + 4096, HEAP + 8192
        vm.mem_write(base + 0x825C, b"\1")
        vm.mem_write(base + 0x8270, word(root))
        vm.mem_write(base + 0x8040, word(base + 0x8040))
        vm.mem_write(root, word(dev))
        events = []

        def hook(u, pc, size, ctx):
            if pc not in traps:
                return
            name = traps[pc]
            a, b = [u.reg_read(r) for r in REGS[:2]]
            if name == "IofCompleteRequest":
                assert a == irp and b == 0
            elif name != "PsGetCurrentProcess":
                assert name in ("KeAcquireSpinLockRaiseToDpc", "KeReleaseSpinLock")
                assert a == root + 0x4C
            events.append(name)
            u.reg_write(UC_ARM_REG_R0, current if name == "PsGetCurrentProcess" else 0)

        vm.hook_add(UC_HOOK_CODE, hook)
        # Synthetic process tokens only. No actual driver, handle or service.
        owner, other = 31, 42
        statuses = []
        for current, count in [(owner, 1), (owner, 2), (other, 2)]:
            events.clear()
            vm.mem_write(irp, bytes(128))
            rc = call(vm, base + 0xA0B8, [dev, irp])
            self.assertEqual(
                events,
                [
                    "KeAcquireSpinLockRaiseToDpc",
                    "PsGetCurrentProcess",
                    "KeReleaseSpinLock",
                    "IofCompleteRequest",
                ],
            )
            self.assertEqual(get(vm, irp + 0x18), rc)
            self.assertEqual(get(vm, root + 4), count)
            self.assertEqual(get(vm, root + 8), owner)
            statuses.append(rc)
        self.assertEqual(statuses, [0, 0, 0xC0000136])
        self.assertEqual(win32(statuses + [0xC0000022]), [0, 0, 570, 5])
