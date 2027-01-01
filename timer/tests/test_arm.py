"""Run the ARM binary in the APPX with simulated WP8.1 registry and WinRT calls."""

import base64
import hashlib
import json
import struct
import unittest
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
PACKAGE = BUILD / "LumiaPolicyReader.appx"
CONFIG = BUILD.parent / "setting.local.json"
if not CONFIG.exists():
    CONFIG = BUILD.parent / "setting.example.json"
SETTING = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
KEY_PATH, VALUE_NAME = SETTING["key"], SETTING["value"]
FAKE_KEY = 0x1010


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


class Phone:
    """Adapted from the ARM harness in volte/probe/tests."""

    def __init__(self, test, value=42000, type_code=4, size=4, open_rc=0, query_rc=0):
        self.test = test
        self.value, self.type_code, self.size = value, type_code, size
        self.open_rc, self.query_rc = open_rc, query_rc
        self.requests = []
        self.traps = {}
        self.exit = None
        self.dialogs = []
        with zipfile.ZipFile(PACKAGE) as z:
            self.pe = pefile.PE(data=z.read("LumiaPolicyReader.exe"))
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
            self.requests.append("open")
            self.test.assertEqual((a, self.string(b), c, d), (0x80000002, KEY_PATH, 0, 1))
            if not self.open_rc:
                self.put(p[0], FAKE_KEY)
            return self.open_rc
        if name == "RegQueryValueExW":
            self.requests.append("query")
            self.test.assertEqual(
                (a, self.string(b), c, self.get(p[1])), (FAKE_KEY, VALUE_NAME, 0, 4)
            )
            if not self.query_rc:
                self.put(d, self.type_code)
                self.put(p[1], self.size)
                self.put(p[0], self.value)
            return self.query_rc
        if name == "RegCloseKey":
            self.test.assertEqual(a, FAKE_KEY)
            self.requests.append("close")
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
            self.test.assertEqual(self.string(c), "Lumia Policy Reader")
            self.put(d, self.obj("Dialog"))
            return 0
        if name == "Dialog.15":
            self.put(b, self.obj("Operation"))
            return 0
        if name == "Operation.0":
            self.put(c, self.obj("Info"))
            return 0
        if name == "Info.7":
            self.put(b, 1)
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
        self.test.assertEqual(
            self.requests, ["open"] if self.open_rc else ["open", "query", "close"]
        )
        self.test.assertEqual(len(self.dialogs), 1)
        self.test.assertIn(VALUE_NAME, self.dialogs[0])
        return self.dialogs[0]


class Tests(unittest.TestCase):
    def test_configured_values(self):
        for value in (0, 1, 12, 1234, 42000, 123456, 0x80000000, 0xFFFFFFFF):
            with self.subTest(value=value):
                message = Phone(self, value=value).execute()
                self.assertIn(f"{value} decimal\n0x{value:08X}", message)
                self.assertIn("Configured value only", message)
                self.assertNotIn("error", message)

    def test_unavailable(self):
        for params, expected in [
            ({"open_rc": 5}, "Access denied\nOpen error 5"),
            ({"query_rc": 5}, "Access denied\nQuery error 5"),
            ({"open_rc": 2}, "Key unavailable in app view"),
            ({"open_rc": 3}, "Key unavailable in app view"),
            ({"query_rc": 2}, "Value missing in app view"),
            ({"query_rc": 234}, "Unexpected type or size"),
            ({"query_rc": 87}, "Registry read failed"),
            ({"type_code": 1}, "Type 1, bytes 4"),
            ({"size": 2}, "Type 4, bytes 2"),
        ]:
            with self.subTest(params=params):
                message = Phone(self, **params).execute()
                self.assertIn(expected, message)
                self.assertNotIn(" decimal", message)
                self.assertIn("SOFTWARE copy", message)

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
            self.assertEqual(manifest.find(".//{*}Identity").get("Version"), "0.1.0.0")
            self.assertEqual(manifest.find(".//{*}OSMinVersion").text, "6.3.1")
            self.assertEqual(manifest.find(".//{*}Identity").get("ProcessorArchitecture"), "arm")
            p = pefile.PE(data=z.read(manifest.find(".//{*}Application").get("Executable")))
            self.assertEqual(p.FILE_HEADER.Machine, 0x1C4)
            self.assertTrue(p.OPTIONAL_HEADER.DllCharacteristics & 0x1000)

            self.assertIsNone(manifest.find(".//{*}Capabilities"))
            self.assertIsNone(manifest.find(".//{*}Extensions"))
            self.assertEqual(
                manifest.find(".//{*}Identity").get("Name"), "LumiaStuff.LumiaPolicyReader"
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
