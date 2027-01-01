"""Run the ARM binary in the APPX with simulated WP8.1 registry and WinRT calls."""

import zlib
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
PACKAGE = BUILD / "LumiaTimerCheck.appx"
KEY_PATH = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\BackgroundModel\Policy"
VALUE_NAME = "PolicyPeriod"

INFO_UUID = uuid.UUID("00000036-0000-0000-c000-000000000046").bytes_le


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


class Phone:
    """Run the compiled phone executable with stubbed system services."""

    def __init__(self, test, fault=None, system=None):
        self.test = test
        self.fault = fault or {}
        self.system = system or {}
        self.attempts = []
        self.hkey = self.exit = self.fh = None
        self.traps = {}
        self.dialogs = []
        self.role = "LumiaTimerCheck.exe"
        with zipfile.ZipFile(PACKAGE) as z:
            self.pe = pefile.PE(data=z.read(self.role))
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
        if name == "GetLastError":
            return 5
        if name == "RegOpenKeyExW":
            self.test.assertEqual((a, self.string(b), c, d), (0x80000002, KEY_PATH, 0, 1))
            if self.fault.get("key"):
                return 5
            self.hkey = 0x1010
            self.put(p[0], self.hkey)
            return 0
        if name == "RegQueryValueExW":
            self.test.assertEqual((a, self.string(b), self.get(p[1])), (self.hkey, VALUE_NAME, 4))
            self.put(d, 4)
            self.put(p[0], self.fault.get("period", 120000))
            return 0
        if name == "RegCloseKey":
            self.test.assertEqual(a, self.hkey)
            self.hkey = None
            return 0
        if name == "GetSystemDirectoryW":
            return self.wide(a, r"C:\Windows\System32")
        if name == "CreateFileW":
            self.test.assertEqual((b, c, d, p[0]), (0x80000000, 7, 0, 3))
            self.test.assertIsNone(self.fh)
            path = self.string(a)
            self.test.assertTrue(path.startswith("C:\\Windows\\System32\\"))
            self.blob = self.system.get(path.split("\\")[-1])
            if self.blob is None:
                return 0xffffffff
            self.fh = 66
            return self.fh
        if name in ("GetFileSize", "ReadFile", "CloseHandle"):
            self.test.assertEqual(a, self.fh)
            if name == "GetFileSize":
                return len(self.blob)
            if name == "CloseHandle":
                self.fh = None
                return 1
            chunk, self.blob = self.blob[:c], self.blob[c:]
            self.u.mem_write(b, chunk)
            self.put(d, len(chunk))
            return 1
        if name == "OutputDebugStringA":
            raise AssertionError(self.string(a, False))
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

    def wide(self, p, text):
        self.u.mem_write(p, (text + "\0").encode("utf-16le"))
        return len(text)

    def ui(self, name, a, b, c, d):
        if name == "TimeTrigger.6":
            self.test.assertEqual(c, 0)
            self.test.assertIn(b, (1, 15))
            self.attempts.append(b)
            if b == 1 and self.fault.get("floor"):
                return 0x80070057
            self.put(d, self.obj("Timer"))
            return 0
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
            expected = {
                "Windows.ApplicationModel.Background.TimeTrigger": "38c682fe-9b54-45e6-b2f3-269b87a6f734",
                "Windows.ApplicationModel.Core.CoreApplication": "0aacf7a4-5e1d-49df-8034-fb6a68bc5ed1",
                "Windows.UI.Popups.MessageDialog": "2d161777-a66f-4ea5-bb87-793ffa4941f2",
            }
            self.test.assertEqual(self.u.mem_read(b, 16), uuid.UUID(expected[self.string(a)]).bytes_le)
            if self.fault.get("factory") and self.string(a).endswith(".TimeTrigger"):
                return 0x80040154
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
            self.test.assertEqual(self.string(c), "Lumia Timer Check")
            self.put(d, self.obj("Dialog"))
            return 0
        if name == "Dialog.15":
            self.put(b, self.obj("Operation"))
            return 0
        if name == "Operation.0":
            self.test.assertEqual(self.u.mem_read(b, 16), INFO_UUID)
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
        self.u.emu_start(entry, STOP, count=80000000)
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
        self.test.assertIsNone(self.fh)
        self.test.assertEqual(len(self.dialogs), 1)
        return self.dialogs[0]


class Tests(unittest.TestCase):
    def test_before(self):
        files = {
            "Windows.ApplicationModel.Background.TimeBroker.dll": bytes(40960),
            "TimeBrokerServer.dll": bytes(192512),
            "PSMSRV.dll": bytes(122880),
        }
        phone = Phone(self, fault={"floor": True, "period": 1800000}, system=files)
        msg = phone.execute()
        self.assertIn("1800000 ms", msg)
        for blob in files.values():
            self.assertIn("%08X" % zlib.crc32(blob), msg)
        self.assertEqual(phone.attempts, [1, 15])
        self.assertIn("1 min   0x80070057", msg)
        self.assertIn("15 min   accepted", msg)
        self.assertIn("No timer registered.", msg)

    def test_accepted(self):
        phone = Phone(self, fault={"period": 60000}, system={"PSMSRV.dll": b"short"})
        msg = phone.execute()
        self.assertIn("60000 ms", msg)
        self.assertIn("1 min   accepted", msg)
        self.assertIn("15 min   accepted", msg)
        self.assertEqual(msg.count("?"), 3)

    def test_read_failure(self):
        phone = Phone(self, fault={"key": True, "factory": True})
        msg = phone.execute()
        self.assertIn("error 5", msg)
        self.assertEqual(msg.count("0x80040154"), 2)
        self.assertEqual(phone.attempts, [])

    def test_read_only(self):
        phone = Phone(self)
        self.assertEqual(phone.pe.FILE_HEADER.Machine, 0x1c4)
        allowed = set(("OutputDebugStringA ExitProcess RegCloseKey RegOpenKeyExW RegQueryValueExW Sleep GetSystemDirectoryW "
                       "CreateFileW ReadFile CloseHandle GetFileSize GetLastError RoGetActivationFactory "
                       "RoInitialize RoUninitialize WindowsCreateString WindowsDeleteString").split())
        self.assertFalse(set(phone.traps.values()) - allowed)
        with zipfile.ZipFile(PACKAGE) as z:
            self.assertIsNone(z.testzip())
            manifest = ET.fromstring(z.read("AppxManifest.xml"))
            self.assertFalse(manifest.findall(".//{*}Extension"))
            self.assertFalse(manifest.findall(".//{*}Capability"))
            self.assertEqual(z.read(phone.role), (BUILD / phone.role).read_bytes())


if __name__ == "__main__":
    unittest.main()
