"""Run the ARM binary in the APPX with simulated WP8.1 registry and WinRT calls."""

import base64
import hashlib
import struct
import unittest
import uuid
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta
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
PACKAGE = BUILD / "LumiaTimerTrace.appx"
KEY_PATH = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\BackgroundModel\Policy"
VALUE_NAME = "PolicyPeriod"

COMMAND_UUID = uuid.UUID("a21a8189-26b0-4676-ae94-54041bc125e8").bytes_le
UNKNOWN_UUID = uuid.UUID("00000000-0000-0000-c000-000000000046").bytes_le
INFO_UUID = uuid.UUID("00000036-0000-0000-c000-000000000046").bytes_le


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


class Phone:
    """Adapted from the ARM harness in volte/probe/tests."""

    def __init__(
        self,
        test,
        mode="app",
        choices=(),
        fault=None,
        log=b"",
        active=0,
        sec=0,
        stamp=33,
        system=None,
        settings=None,
    ):
        self.test = test
        self.choices = list(choices)
        self.fault = fault or {}
        self.settings = settings if settings is not None else {}
        self.writes = []
        self.boxes = {}
        self.hkey = None
        self.buttons = []
        self.labels = {}
        self.traps = {}
        self.exit = None
        self.dialogs = []
        self.log = log
        self.active = active
        self.sec = sec
        self.stamp = stamp
        self.system = system or {}
        self.fh = None
        self.registrations = 0
        self.task_name = "LumiaTimerTraceTimer"
        self.role = "LumiaTimerTrace.exe" if mode == "app" else "Recorder.dll"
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
        if name == "GetTickCount":
            return 1000000 + self.sec * 1000
        if name in ("GetLocalTime", "GetSystemTime"):
            t = datetime(2026, 1, 1, 9, 0, 0) + timedelta(
                seconds=self.sec, hours=8 if name == "GetLocalTime" else 0
            )
            self.u.mem_write(
                a, struct.pack("<8H", t.year, t.month, 4, t.day, t.hour, t.minute, t.second, 123)
            )
            return 0
        if name == "GetModuleHandleW":
            self.test.assertEqual(self.string(a), "ntdll.dll")
            return 0 if self.fault.get("no_ntdll") else 44
        if name == "GetProcAddress":
            self.test.assertEqual((a, self.string(b, False)), (44, "NtQueryWnfStateData"))
            return self.trap("QueryState")
        if name == "QueryState":
            self.test.assertEqual(
                (self.get(a), self.get(a + 4), b, c, p[0], self.get(p[1])),
                (0xA3BC0875, 0x41C6072F, 0, 0, 0, 0),
            )
            self.put(d, self.stamp)
            return self.fault.get("state", 0)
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
            self.test.assertIsNone(self.fh)
            path = self.string(a)
            self.pos = 0
            self.writing = False
            if path == r"C:\LocalState\timing.log":
                self.test.assertIn((b, c, d, p[0]), [(4, 3, 0, 4), (0x80000000, 3, 0, 3)])
                self.writing = b == 4
                if self.fault.get("file"):
                    return 0xFFFFFFFF
                self.open_file = self.log
            else:
                self.test.assertEqual((b, c, d, p[0]), (0x80000000, 7, 0, 3))
                self.test.assertIn(
                    path.split("\\")[-1],
                    [
                        "Windows.ApplicationModel.Background.TimeBroker.dll",
                        "TimeBrokerServer.dll",
                        "PSMSRV.dll",
                    ],
                )
                self.test.assertTrue(path.startswith("C:\\Windows\\System32\\"))
                if path.split("\\")[-1] not in self.system:
                    return 0xFFFFFFFF
                self.open_file = self.system[path.split("\\")[-1]]
            self.fh = 66
            return self.fh
        if name in ("SetFilePointer", "GetFileSize", "ReadFile", "WriteFile", "CloseHandle"):
            self.test.assertEqual(self.fh, a)
            if name == "GetFileSize":
                return len(self.open_file)
            if name == "SetFilePointer":
                self.test.assertEqual((c, d), (0, 0))
                self.pos = b
                return b
            if name == "WriteFile":
                self.test.assertTrue(self.writing)
                self.test.assertEqual(c, 83)
                if self.fault.get("write"):
                    return 0
                self.log += bytes(self.u.mem_read(b, c))
                self.put(d, c)
                return 1
            if name == "ReadFile":
                self.test.assertFalse(self.writing)
                content = self.open_file[self.pos : self.pos + c]
                if content:
                    self.u.mem_write(b, content)
                self.pos += len(content)
                self.put(d, len(content))
                return 1
            self.fh = None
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

    def hstr(self, s):
        p = self.next_obj
        self.next_obj += len(s) * 2 + 10
        self.wide(p, s)
        return p

    def ui(self, name, a, b, c, d):
        if name == "PowerManager.6":
            if self.fault.get("power_api"):
                return 0x80004001
            self.put(b, self.fault.get("saver", 0))
            return 0
        if name == "BackgroundExecutionManager.10":
            self.put(b, self.fault.get("access", 2))
            return 0
        if name == "Current.10":
            if self.fault.get("settings"):
                return 0x80070005
            self.put(b, self.obj("Settings"))
            return 0
        if name == "Settings.8":
            self.put(b, self.obj("Values"))
            return 0
        if name == "Values.0":
            self.test.assertEqual(
                self.u.mem_read(b, 16), uuid.UUID("1b0d3570-0877-5ec2-8a2c-3b9539506aca").bytes_le
            )
            self.put(c, self.obj("KV"))
            return 0
        if name == "PropertyValue.11":
            box = self.obj("Box")
            self.boxes[box] = b
            self.put(c, box)
            return 0
        if name in ("KV.10", "KV.6"):
            key = self.string(b)
            self.test.assertEqual(key, "Trace02.LastStage")
            if name == "KV.10":
                self.u.mem_write(d, bytes([int(key in self.settings)]))
                self.settings[key] = self.boxes[c]
                self.writes.append(self.boxes[c])
                return 0
            if key not in self.settings:
                return 0x8000000B
            box = self.obj("Box")
            self.boxes[box] = self.settings[key]
            self.put(c, box)
            return 0
        if name == "Box.0":
            self.test.assertEqual(
                self.u.mem_read(b, 16), uuid.UUID("4bd682dd-7554-40e9-9a9b-82654ede7e62").bytes_le
            )
            self.put(c, a)
            return 0
        if name == "Box.12":
            self.put(b, self.boxes[a])
            return 0
        pairs = {
            "ApplicationData.6": "Current",
            "Current.12": "Folder",
            "BackgroundTaskRegistration.6": "Map",
            "Items.6": "Iterator",
            "Iterator.6": "Pair",
            "Pair.7": "Registration",
            "BackgroundExecutionManager.6": "Access",
        }
        if name in pairs:
            self.put(b, self.obj(pairs[name]))
            return 0
        if name == "Map.7":
            self.put(b, self.active)
            return 0
        if name == "Map.0":
            sig = "pinterface({faa585ea-6214-4217-afda-7f46de5869b3};pinterface({02b51929-c1c4-4a7e-8940-0312b5c18500};g16;{10654cc2-a26e-43bf-8c12-1fb40dbfbfa0}))"
            self.test.assertEqual(
                self.u.mem_read(b, 16),
                uuid.uuid5(uuid.UUID("11f47ad5-7b73-42c0-abae-878b1e16adee"), sig).bytes_le,
            )
            self.put(c, self.obj("Items"))
            return 0
        if name == "Folder.0":
            self.put(c, self.obj("Item"))
            return 0
        if name == "Item.12":
            self.put(b, self.hstr(r"C:\LocalState"))
            return 0
        if name == "WindowsGetStringRawBuffer":
            self.put(b, len(self.string(a)))
            return a
        if name == "Registration.7":
            self.put(b, self.hstr(self.fault.get("name", self.task_name)))
            return 0
        if name == "Registration.12":
            self.test.assertEqual(b, 0)
            self.active = 0
            return 0
        if name == "Access.0":
            self.put(c, self.obj("AccessInfo"))
            return 0
        if name == "AccessInfo.7":
            self.put(b, 1)
            return 0
        if name == "Access.8":
            self.put(b, self.fault.get("access", 2))
            return 0
        if name == "RoActivateInstance":
            if self.string(a) == "LumiaTimerTrace.Recorder":
                if self.fault.get("activate"):
                    return 0x80040154
                self.put(b, self.obj("Preview"))
                return 0
            self.test.assertEqual(
                self.string(a), "Windows.ApplicationModel.Background.BackgroundTaskBuilder"
            )
            self.put(b, self.obj("Raw"))
            return 0
        if name == "Preview.0":
            self.test.assertEqual(
                self.u.mem_read(b, 16), uuid.UUID("7d13d534-fd12-43ce-8c22-ea1ff13c06df").bytes_le
            )
            self.put(c, a)
            return 0
        if name in ("Raw.0", "Timer.0"):
            self.put(c, self.obj("Builder" if name == "Raw.0" else "BaseTrigger"))
            if name == "Timer.0":
                self.base_trigger = self.get(c)
            return 0
        if name == "Builder.10":
            self.test.assertEqual(self.string(b), self.task_name)
            return 0
        if name == "Builder.6":
            self.test.assertEqual(self.string(b), "LumiaTimerTrace.Recorder")
            return 0
        if name == "TimeTrigger.6":
            self.test.assertEqual((b, c), (1, 0))
            if self.fault.get("floor"):
                return 0x80070057
            self.put(d, self.obj("Timer"))
            return 0
        if name == "Builder.8":
            self.test.assertEqual(b, self.base_trigger)
            return 0
        if name == "Builder.12":
            self.test.assertEqual(self.active, 0)
            self.registrations += 1
            if self.fault.get("register"):
                return 0x80004005
            self.active = 1
            self.put(b, self.obj("Registration"))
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
                "Windows.Phone.System.Power.PowerManager": "25de8fd0-1c5b-11e1-bddb-0800200c9a66",
                "Windows.Foundation.PropertyValue": "629bdbc8-d932-4ff4-96b9-8d96c5c1e858",
            }
            if self.string(a) in expected:
                self.test.assertEqual(
                    self.u.mem_read(b, 16), uuid.UUID(expected[self.string(a)]).bytes_le
                )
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
            self.test.assertEqual(self.string(c), "Lumia Timer Trace")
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
        self.test.assertEqual(self.choices, [])
        return self.dialogs[-1]

    def record(self):
        # Simulate a separate background host resolving the class by name.
        exports = {
            e.name.decode(): self.pe.OPTIONAL_HEADER.ImageBase + e.address
            for e in self.pe.DIRECTORY_ENTRY_EXPORT.symbols
        }
        out = 0x7001F000
        f = exports["DllGetActivationFactory"]
        self.test.assertNotEqual(self.invoke(f, self.hstr("Another.Class"), out), 0)
        self.test.assertEqual(self.get(out), 0)
        self.test.assertEqual(self.invoke(f, self.hstr("LumiaTimerTrace.Recorder"), out), 0)
        fac = self.get(out)

        def method(obj, n, *args):
            return self.invoke(self.get(self.get(obj) + 4 * n), obj, *args)

        self.test.assertEqual(method(fac, 6, out), 0)
        task = self.get(out)
        iid = out + 32
        self.u.mem_write(iid, uuid.UUID("7d13d534-fd12-43ce-8c22-ea1ff13c06df").bytes_le)
        self.test.assertEqual(method(task, 0, iid, out), 0)
        self.test.assertEqual(self.get(out), task)
        result = method(task, 6, 0x1234)
        self.test.assertEqual(self.u.reg_read(UC_ARM_REG_PC), STOP)
        self.test.assertIsNone(self.fh)
        self.test.assertIsNone(self.hkey)
        return result


class Tests(unittest.TestCase):
    def test_start_and_close(self):
        p = Phone(self, choices=["Close"])
        p.execute()
        self.assertEqual((p.active, p.log), (0, b""))
        p = Phone(self, choices=["Start"])
        self.assertIn("Timer registered", p.execute())
        self.assertEqual((p.active, p.registrations), (1, 1))
        self.assertEqual(
            p.log,
            b"start 2026-01-01T09:00:00.123Z 17:00:00 0001000000 0000000033 00000000 0000120000\r\n",
        )

    def test_silent_capture_and_stop(self):
        p = Phone(self, choices=["Start"])
        p.execute()
        for elapsed, stamp in [(100, 34), (179, 34), (221, 35), (239, 35), (341, 36)]:
            p = Phone(self, mode="task", sec=elapsed, stamp=stamp, log=p.log)
            self.assertEqual(p.record(), 0)
        p = Phone(self, choices=["Close"], active=1, log=p.log)
        report = p.execute()
        self.assertIn("5 rows   Max gap 102s", report)
        self.assertIn("17:03:59    18s    35", report)
        self.assertIn("17:05:41    102s    36", report)
        self.assertEqual((p.active, p.registrations), (1, 0))
        stop = Phone(self, choices=["Stop"], active=1, log=p.log)
        self.assertIn("stopped", stop.execute())
        self.assertEqual(stop.active, 0)
        self.assertEqual(stop.log, p.log)

    def test_stamps_are_not_invocations(self):
        settings = {}
        p = Phone(self, choices=["Start"], settings=settings, stamp=76, fault={"saver": 1})
        self.assertIn("Marker test OK", p.execute())
        self.assertEqual(p.writes, [0x52020001])
        self.assertNotIn(b"entry", p.log)
        view = Phone(
            self,
            choices=["Close"],
            active=1,
            settings=settings,
            stamp=89,
            sec=1260,
            log=p.log,
            fault={"saver": 1},
        )
        report = view.execute()
        for expected in ("Stamp 89", "Saver ON  Access allowed", "Run marker waiting", "0 rows"):
            self.assertIn(expected, report)
        self.assertEqual(view.writes, [])
        self.assertEqual(view.log, p.log)

    def test_task_marker_persists_on_stop(self):
        settings = {}
        p = Phone(self, choices=["Start"], settings=settings)
        self.assertIn("Saver off  Access allowed", p.execute())
        task = Phone(self, mode="task", settings=settings, log=p.log, sec=120)
        self.assertEqual(task.record(), 0)
        self.assertEqual(task.writes, [0x52020002, 0x52020003])
        view = Phone(self, choices=["Stop"], active=1, settings=settings, log=task.log)
        report = view.execute()
        self.assertIn("Run marker saved", report)
        self.assertIn("1 row", report)
        self.assertEqual(view.active, 0)
        self.assertEqual(view.writes, [])

    def test_task_log_failure_visible(self):
        for fault, err in [("write", "00000005"), ("file", "00000005")]:
            settings = {}
            p = Phone(self, choices=["Start"], settings=settings)
            p.execute()
            task = Phone(
                self, mode="task", settings=settings, log=p.log, sec=120, fault={fault: True}
            )
            self.assertNotEqual(task.record(), 0)
            self.assertEqual(task.writes, [0x52020002, int(err, 16)])
            self.assertEqual(p.log, task.log)
            view = Phone(self, choices=["Close"], active=1, settings=settings, log=task.log)
            report = view.execute()
            self.assertIn("Run marker error " + err, report)
            self.assertIn("0 rows", report)

    def test_no_stale_marker_and_optional_apis(self):
        settings = {"Trace02.LastStage": 0x52020003}
        p = Phone(
            self, choices=["Start"], settings=settings, fault={"settings": True, "power_api": True}
        )
        report = p.execute()
        self.assertIn("Saver ?", report)
        self.assertIn("Marker unavailable", report)
        self.assertTrue(p.log.startswith(b"sNoMk "))
        self.assertEqual(p.active, 1)
        task = Phone(
            self, mode="task", settings=settings, log=p.log, sec=120, fault={"settings": True}
        )
        self.assertEqual(task.record(), 0)
        self.assertEqual(task.writes, [])
        view = Phone(self, choices=["Close"], active=1, settings=settings, log=task.log)
        report = view.execute()
        self.assertIn("Run marker ?", report)
        self.assertNotIn("saved", report)
        self.assertIn("1 row", report)

    def test_interrupted_and_denied(self):
        settings = {"Trace02.LastStage": 0x52020002}
        view = Phone(self, choices=["Close"], active=1, settings=settings, fault={"access": 3})
        report = view.execute()
        self.assertIn("Run marker entered", report)
        self.assertIn("Access denied", report)

    def test_no_wrong_unregistration(self):
        p = Phone(self, choices=["Stop"], active=1, fault={"name": "Other"})
        self.assertIn("Stop timer", p.execute())
        self.assertEqual(p.active, 1)

    def test_errors(self):
        for k, v, msg in [
            ("activate", True, "Activate Recorder.dll"),
            ("access", 3, "Background access"),
            ("file", True, "Open local log"),
            ("write", True, "Open local log"),
            ("floor", True, "80070057"),
            ("register", True, "Register timer"),
        ]:
            p = Phone(self, choices=["Start"], fault={k: v})
            self.assertIn(msg, p.execute())
            self.assertEqual(p.active, 0)
        p = Phone(self, mode="task", fault={"write": True})
        self.assertNotEqual(p.record(), 0)
        self.assertFalse(p.log)

    def test_unsupported_reads(self):
        for fault, code in [({"no_ntdll": True}, "C000007A"), ({"state": 0xC0000022}, "C0000022")]:
            p = Phone(self, mode="task", fault={**fault, "key": True})
            self.assertEqual(p.record(), 0)
            self.assertTrue(p.log.endswith((code + " 0000000000\r\n").encode()))
            p = Phone(self, choices=["Close"], active=1, log=p.log, fault=fault)
            self.assertIn("17:00:00    -    ?", p.execute())

    def test_history_limit(self):
        p = Phone(self, mode="task")
        self.assertEqual(p.record(), 0)
        p = Phone(self, active=1, choices=["Close"], log=p.log * 520)
        self.assertIn("512+ rows", p.execute())
        p = Phone(self, active=1, choices=["Close"], log=b"bad")
        self.assertIn("incomplete", p.execute())
        p = Phone(self, mode="task")
        p.record()
        start = Phone(self, choices=["Start"], log=p.log)
        start.execute()
        view = Phone(self, active=1, choices=["Close"], log=start.log)
        self.assertIn("0 rows", view.execute())

    def test_identification(self):
        import zlib

        data = b"A" * 40960
        p = Phone(
            self,
            choices=["Close"],
            system={"Windows.ApplicationModel.Background.TimeBroker.dll": data},
        )
        self.assertIn(f"{zlib.crc32(data):08X}", p.execute())

    def test_appx(self):
        with zipfile.ZipFile(PACKAGE) as z:
            self.assertIsNone(z.testzip())
            root = ET.fromstring(z.read("AppxBlockMap.xml"))
            self.assertEqual(len(root), 8)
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
            self.assertEqual([f.get("Type") for f in manifest.findall(".//{*}Task")], ["timer"])
            self.assertEqual(
                manifest.find(".//{*}ActivatableClass").get("ActivatableClassId"),
                "LumiaTimerTrace.Recorder",
            )
            bg = pefile.PE(data=z.read("Recorder.dll"))
            self.assertEqual(bg.FILE_HEADER.Machine, 0x1C4)
            self.assertEqual(
                {e.name for e in bg.DIRECTORY_ENTRY_EXPORT.symbols},
                {b"DllGetActivationFactory", b"DllCanUnloadNow"},
            )
            for img in (p, bg):
                funcs = {f.name for lib in img.DIRECTORY_ENTRY_IMPORT for f in lib.imports}
                self.assertEqual(
                    {x for x in funcs if x.startswith(b"Reg")},
                    {b"RegOpenKeyExW", b"RegCloseKey", b"RegQueryValueExW"},
                )
                self.assertEqual(
                    {lib.dll.lower() for lib in img.DIRECTORY_ENTRY_IMPORT},
                    {b"kernelbase.dll", b"combase.dll"},
                )
            self.assertNotIn(b"RoActivateInstance", funcs)


if __name__ == "__main__":
    unittest.main()
