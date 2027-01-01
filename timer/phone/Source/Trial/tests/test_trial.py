"""Run the ARM binary in the APPX with simulated WP8.1 registry and WinRT calls."""

import base64
import hashlib
import struct
import unittest
import uuid
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import pefile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_C1_C0_2,
    UC_ARM_REG_FPEXC,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)

BUILD = Path(__file__).resolve().parents[1] / "probe" / "build"
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
TRAPS = 0x50000000
STACK = 0x60018000
STOP = 0x5000FFC0
PACKAGE = BUILD / "LumiaTimerTrial.appx"
KEY_PATH = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\BackgroundModel\Policy"
VALUE_NAME = "PolicyPeriod"
BASELINE, TWO, ONE = 1800000, 120000, 60000
COMMAND_UUID = uuid.UUID("a21a8189-26b0-4676-ae94-54041bc125e8").bytes_le
UNKNOWN_UUID = uuid.UUID("00000000-0000-0000-c000-000000000046").bytes_le
INFO_UUID = uuid.UUID("00000036-0000-0000-c000-000000000046").bytes_le


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


class Phone:
    """Adapted from the ARM harness in volte/probe/tests."""

    def __init__(self, test, initial=BASELINE, choices=(), fault=None):
        self.test = test
        self.initial = self.value = initial
        self.choices = list(choices)
        self.fault = fault or {}
        self.open_count = 0
        self.hkey = None
        self.sets = []
        self.buttons = []
        self.labels = {}
        self.answered = False
        self.requests = []
        self.traps = {}
        self.exit = None
        self.dialogs = []
        with zipfile.ZipFile(PACKAGE) as z:
            self.pe = pefile.PE(data=z.read("LumiaTimerTrial.exe"))
        self.u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        # Windows ARM enables VFP/NEON. Clang uses it to initialize structures.
        self.u.reg_write(UC_ARM_REG_C1_C0_2, 0x00F00000)
        self.u.reg_write(UC_ARM_REG_FPEXC, 0x40000000)
        base = self.pe.OPTIONAL_HEADER.ImageBase
        self.entry = base + self.pe.OPTIONAL_HEADER.AddressOfEntryPoint
        self.u.mem_map(base, self.pe.OPTIONAL_HEADER.SizeOfImage)
        self.u.mem_write(base, self.pe.get_memory_mapped_image())
        self.u.mem_map(TRAPS, 0x10000)
        self.u.mem_map(0x60000000, 0x20000)
        self.u.mem_map(0x70000000, 0x20000)
        self.next_obj = 0x70000000
        for lib in self.pe.DIRECTORY_ENTRY_IMPORT:
            for symbol in lib.imports:
                self.put(symbol.address, self.trap(symbol.name.decode()))
        self.u.hook_add(UC_HOOK_CODE, self.hook, begin=TRAPS, end=TRAPS + 0xFFBF)

    def trap(self, name):
        p = TRAPS + len(self.traps) * 4
        self.traps[p] = name
        self.u.mem_write(p, b"\x70\x47")  # bx lr
        return p | 1

    def put(self, addr, value):
        self.u.mem_write(addr, word(value))

    def get(self, addr):
        return struct.unpack("<I", self.u.mem_read(addr, 4))[0]

    def string(self, addr, wide=True):
        unit = 2 if wide else 1
        data = bytearray()
        for i in range(1024):
            raw = self.u.mem_read(addr + i * unit, unit)
            if not any(raw):
                break
            data.extend(raw)
        return data.decode("utf-16le" if wide else "ascii")

    def hook(self, u, pc, size, unused):
        name = self.traps[pc]
        a, b, c, d = [u.reg_read(r) for r in REGS]
        sp = u.reg_read(UC_ARM_REG_SP)
        params = [self.get(sp + i * 4) for i in range(4)]
        rc = self.dispatch(name, a, b, c, d, params)
        u.reg_write(UC_ARM_REG_R0, rc & 0xFFFFFFFF)

    def dispatch(self, name, a, b, c, d, p):
        if name == "RegOpenKeyExW":
            self.open_count += 1
            self.test.assertIsNone(self.hkey)
            access = 3 if self.open_count == 2 else 1
            if access == 3:
                self.test.assertTrue(self.answered)
            self.test.assertEqual((a, self.string(b), c, d), (0x80000002, KEY_PATH, 0, access))
            self.requests.append("rw" if access == 3 else "ro")
            rc = self.fault.get(("open", self.open_count), 0)
            if not rc:
                self.hkey = 0xABC0 + self.open_count
                self.put(p[0], self.hkey)
            return rc
        if name == "RegQueryValueExW":
            self.test.assertEqual(
                (a, self.string(b), c, self.get(p[1])), (self.hkey, VALUE_NAME, 0, 4)
            )
            self.requests.append("read")
            rc = self.fault.get(("query", self.open_count), 0)
            if not rc:
                self.put(d, self.fault.get(("type", self.open_count), 4))
                self.put(p[1], self.fault.get(("size", self.open_count), 4))
                self.put(p[0], self.fault.get(("value", self.open_count), self.value))
            return rc
        if name == "RegSetValueExW":
            self.test.assertTrue(self.answered)
            self.test.assertEqual(self.requests, ["ro", "read", "close", "rw", "read"])
            self.test.assertEqual((a, self.string(b), c, d, p[1]), (self.hkey, VALUE_NAME, 0, 4, 4))
            v = self.get(p[0])
            self.test.assertIn(
                (self.initial, v), [(BASELINE, TWO), (TWO, BASELINE), (TWO, ONE), (ONE, BASELINE)]
            )
            self.sets.append(v)
            self.requests.append("set")
            rc = self.fault.get("set", 0)
            if not rc:
                self.value = v
            return rc
        if name == "RegCloseKey":
            self.test.assertEqual(a, self.hkey)
            self.requests.append("close")
            self.hkey = None
            return 0
        if name == "ExitProcess":
            self.exit = a
            self.u.emu_stop()
            return 0
        return self.ui(name, a, b, c, d)

    def obj(self, kind):
        ptr = self.next_obj
        self.next_obj += 128
        self.put(ptr, ptr + 4)
        for i in range(20):
            self.put(ptr + 4 + i * 4, self.trap(f"{kind}.{i}"))
        return ptr

    def ui(self, name, a, b, c, d):
        if name in (
            "RoInitialize",
            "RoUninitialize",
            "WindowsDeleteString",
            "Sleep",
        ):
            return 0
        if name == "WindowsCreateString":
            addr = self.next_obj
            self.next_obj += 2 * b + 16
            self.u.mem_write(addr, bytes(self.u.mem_read(a, 2 * b)) + bytes(2))
            self.put(c, addr)
            return 0
        if name == "RoGetActivationFactory":
            if self.string(a) == "Windows.UI.Popups.UICommand":
                self.test.assertEqual(self.u.mem_read(b, 16), COMMAND_UUID)
                if self.fault.get("factory"):
                    return -1
            self.put(c, self.obj(self.string(a).split(".")[-1]))
            return 0
        if name == "CoreApplication.13":
            self.source = b
            self.u.emu_stop()
            return 0
        if name.endswith((".2", ".1")):
            return 1
        if name == "Window.9":
            self.put(b, self.obj("Dispatcher"))
            return 0
        if name in ("Window.18", "Dispatcher.7"):
            return 0
        if name == "MessageDialog.7":
            self.dialogs.append(self.string(b))
            self.test.assertEqual(self.string(c), "Lumia Timer Trial")
            self.put(d, self.obj("Dialog"))
            self.buttons = []
            self.default = self.cancel = None
            return 0
        if name == "Dialog.8":
            self.put(b, self.obj("List"))
            return 0
        if name == "UICommand.6":
            obj = self.obj("Button")
            self.labels[obj] = self.string(b)
            self.put(c, obj)
            return 0
        if name == "List.13":
            self.buttons.append(b)
            return 0
        if name == "Dialog.10":
            self.default = b
            return 0
        if name == "Dialog.12":
            self.cancel = b
            return 0
        if name == "Dialog.15":
            self.put(b, self.obj("Operation"))
            if self.buttons:
                self.test.assertEqual((len(self.buttons), self.default, self.cancel), (2, 0, 0))
                self.test.assertIsNone(self.hkey)
                self.selected = self.choices.pop(0)
                self.test.assertTrue(
                    self.selected
                    in [self.labels[i] for i in self.buttons]
                    + ["null", "back", "unknown", "canceled", "error", "alias", "failed"]
                )
            return 0
        if name == "Operation.0":
            self.test.assertEqual(self.u.mem_read(b, 16), INFO_UUID)
            self.put(c, self.obj("Info"))
            return 0
        if name == "Info.7":
            self.put(b, {"canceled": 2, "error": 3}.get(self.selected, 1) if self.buttons else 1)
            return 0
        if name == "Operation.8":
            self.test.assertTrue(self.buttons)
            if self.selected == "failed":
                return -1
            if self.selected == "null":
                self.put(b, 0)
            elif self.selected == "unknown":
                self.put(b, self.obj("Button"))
            elif self.selected == "back":
                self.put(b, self.buttons[self.cancel])
            elif self.selected == "alias":
                self.put(b, self.buttons[1])
            else:
                self.put(b, next(k for k in self.buttons if self.labels[k] == self.selected))
                self.answered = self.selected in ("Set 2 min", "Set 1 min", "Restore")
            return 0
        if name == "Button.0":
            self.test.assertEqual(self.u.mem_read(b, 16), UNKNOWN_UUID)
            self.put(c, self.buttons[0] if self.selected == "alias" else a)
            return 0
        raise AssertionError(name)

    def invoke(self, entry, *args, stack=STACK):
        self.u.reg_write(UC_ARM_REG_SP, stack)
        self.u.reg_write(UC_ARM_REG_LR, STOP | 1)
        for r, v in zip(REGS, args):
            self.u.reg_write(r, v)
        self.u.emu_start(entry, STOP, count=3000000)
        return self.u.reg_read(UC_ARM_REG_R0)

    def execute(self):
        self.invoke(self.entry)
        save = self.u.context_save()
        out = 0x7001F000
        self.invoke(self.get(self.get(self.source) + 6 * 4), self.source, out, stack=STACK - 0x8000)
        view = self.get(out)
        for slot, args in [(6, [0]), (7, [self.obj("Window")]), (8, [0]), (9, []), (10, [])]:
            result = self.invoke(
                self.get(self.get(view) + 4 * slot), view, *args, stack=STACK - 0x8000
            )
            self.test.assertEqual(self.u.reg_read(UC_ARM_REG_PC), STOP)
            self.test.assertEqual(result, 0)
        self.u.context_restore(save)
        self.u.reg_write(UC_ARM_REG_R0, 0)
        self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=50000)
        self.test.assertEqual(self.exit, 0)
        self.test.assertIsNone(self.hkey)
        self.test.assertEqual(self.choices, [])
        self.test.assertLessEqual(len(self.sets), 1)
        self.test.assertTrue(self.dialogs)
        return self.dialogs[-1]


class Tests(unittest.TestCase):
    def test_trial_and_restore(self):
        for old, target, choices in [
            (BASELINE, TWO, ["Set 2 min"]),
            (TWO, BASELINE, ["Restore...", "Restore"]),
            (TWO, ONE, ["1 min...", "Set 1 min"]),
            (ONE, BASELINE, ["Restore"]),
        ]:
            with self.subTest(old=old, target=target):
                p = Phone(self, old, choices)
                self.assertIn(f"Verified {target} ms", p.execute())
                self.assertEqual(p.value, target)
                self.assertEqual(p.sets, [target])
                self.assertEqual(
                    p.requests,
                    ["ro", "read", "close", "rw", "read", "set", "close", "ro", "read", "close"],
                )
                self.assertIn(f"{old} to {target} ms", p.dialogs[-2])

    def test_cancel_or_invalid_result(self):
        for old, prior in [
            (BASELINE, []),
            (TWO, ["Restore..."]),
            (TWO, ["1 min..."]),
            (TWO, ["back"]),
            (ONE, []),
        ]:
            for choice in [
                "Cancel",
                "back",
                "null",
                "canceled",
                "error",
                "unknown",
                "alias",
                "failed",
            ]:
                with self.subTest(old=old, prior=prior, choice=choice):
                    p = Phone(self, old, [*prior, choice])
                    p.execute()
                    self.assertEqual(p.requests, ["ro", "read", "close"])
                    self.assertEqual(p.sets, [])

    def test_read_and_dialog_failures(self):
        for fault in [
            {("open", 1): 5},
            {("query", 1): 2},
            {("query", 1): 234},
            {("type", 1): 1},
            {("size", 1): 3},
            {"factory": True},
        ]:
            with self.subTest(fault=fault):
                p = Phone(self, fault=fault)
                self.assertIn("No write", p.execute())
                self.assertNotIn("rw", p.requests)
                self.assertEqual(p.sets, [])
        for value in (0, 1, 59999, 900000, 1800001, 0xFFFFFFFF):
            p = Phone(self, value)
            self.assertIn("Unexpected value", p.execute())
            self.assertEqual(p.sets, [])

    def test_write_handle_and_recheck(self):
        for what, code in [("open", 5), ("query", 2), ("value", 900000), ("type", 1), ("size", 0)]:
            with self.subTest(stage=what):
                p = Phone(self, BASELINE, ["Set 2 min"], {(what, 2): code})
                self.assertIn("No write", p.execute())
                self.assertEqual(p.sets, [])
                self.assertEqual(p.value, BASELINE)

    def test_set_failed(self):
        p = Phone(self, BASELINE, ["Set 2 min"], {"set": 5})
        self.assertIn("Set access denied", p.execute())
        self.assertEqual(p.value, BASELINE)
        self.assertIn("Read back 1800000", p.dialogs[-1])
        self.assertNotIn("Verified", p.dialogs[-1])

    def test_uncertain_readback(self):
        for what, code in [
            ("open", 5),
            ("query", 2),
            ("type", 1),
            ("size", 2),
            ("value", BASELINE),
        ]:
            with self.subTest(stage=what):
                p = Phone(self, BASELINE, ["Set 2 min"], {(what, 3): code})
                m = p.execute()
                self.assertNotIn("Verified", m)
                self.assertIn("Policy Reader", m)
                self.assertEqual(p.sets, [TWO])

    def test_appx(self):
        with zipfile.ZipFile(PACKAGE) as z:
            self.assertIsNone(z.testzip())
            root = ET.fromstring(z.read("AppxBlockMap.xml"))
            self.assertEqual(len(root), 7)
            for f in root:
                name = f.attrib["Name"].replace("\\", "/")
                data = z.read(name)
                self.assertEqual(int(f.attrib["Size"]), len(data))
                self.assertEqual(int(f.attrib["LfhSize"]), 30 + len(name))
                self.assertEqual(
                    [e.attrib["Hash"] for e in f],
                    [
                        base64.b64encode(hashlib.sha256(data[k : k + 65536]).digest()).decode()
                        for k in range(0, len(data), 65536)
                    ],
                )
            manifest = ET.fromstring(z.read("AppxManifest.xml"))
            self.assertEqual(manifest.find(".//{*}Identity").get("Version"), "0.2.0.0")
            self.assertEqual(manifest.find(".//{*}OSMinVersion").text, "6.3.1")
            self.assertEqual(manifest.find(".//{*}Identity").get("ProcessorArchitecture"), "arm")
            p = pefile.PE(data=z.read(manifest.find(".//{*}Application").get("Executable")))
            self.assertEqual(p.FILE_HEADER.Machine, 0x1C4)
            self.assertTrue(p.OPTIONAL_HEADER.DllCharacteristics & 0x1000)

            self.assertIsNone(manifest.find(".//{*}Capabilities"))
            self.assertIsNone(manifest.find(".//{*}Extensions"))
            self.assertEqual(
                manifest.find(".//{*}Identity").get("Name"), "LumiaStuff.LumiaTimerTrial"
            )
            self.assertEqual(
                {
                    lib.dll.decode().lower(): {i.name.decode() for i in lib.imports}
                    for lib in p.DIRECTORY_ENTRY_IMPORT
                },
                {
                    "kernelbase.dll": {
                        "Sleep",
                        "ExitProcess",
                        "OutputDebugStringA",
                        "RegCloseKey",
                        "RegOpenKeyExW",
                        "RegQueryValueExW",
                        "RegSetValueExW",
                    },
                    "combase.dll": {
                        "RoInitialize",
                        "RoUninitialize",
                        "WindowsCreateString",
                        "WindowsDeleteString",
                        "RoGetActivationFactory",
                    },
                },
            )


if __name__ == "__main__":
    unittest.main()
