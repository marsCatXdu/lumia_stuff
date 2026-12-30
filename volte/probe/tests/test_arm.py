"""Run the built ARM PE with fake OS and QMI endpoints. No radio hardware."""

import base64
import hashlib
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

BUILD = Path(__file__).resolve().parents[1] / "build"
REGS = [UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R3]
TRAPS = 0x50000000
STACK = 0x60018000
STOP = 0x5000FFC0
QUERIES = [
    (2, 0x23),
    (3, 0x4D),
    (9, 0x1E),
    (1, 0x1E),
    (18, 0x29),
    (18, 0x37),
    (33, 0x20),
    (33, 0x21),
]


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


def tlv(tag, data):
    return struct.pack("<BH", tag, len(data)) + data


def response(sid, msg):
    ok = tlv(2, bytes(4))
    if sid == 2:
        return ok + tlv(1, b"PRIVATE-REVISION")
    if sid == 3:
        return ok + tlv(0x11, b"PRIVATE-CELL") + tlv(0x29, b"\1")
    if sid in (9, 1):
        return ok + tlv(0x10, b"\x06\0\0\0\0\0\x01\x20")
    if sid == 18 and msg == 0x37:
        return ok + tlv(0x13, b"\1")
    if sid == 33 and msg == 0x20:
        return tlv(0x10, b"\1") + tlv(0x12, word(2)) + ok + tlv(0x13, b"PRIVATE-IMS")
    if sid == 33:
        return ok + tlv(0x10, word(2)) + tlv(0x11, word(2)) + tlv(0x14, word(1))
    return ok


class Phone:
    """Marshal calls across the ARM register/stack boundary. Test cases set the replies."""

    def __init__(self, case="ok", app=False):
        self.case = case
        self.app = app
        self.log = bytearray()
        self.debug = []
        self.opens = []
        self.released = []
        self.requests = []
        self.seen = []
        self.traps = {}
        self.exit = None
        self.msg = ""
        self.pe = pefile.PE(
            str(BUILD / ("LumiaQmiProbeApp.exe" if app else "LumiaQmiProbe.exe"))
        )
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

    def write_wide(self, ptr, text):
        self.u.mem_write(ptr, (text + "\0").encode("utf-16le"))
        return len(text)

    def hook(self, u, pc, size, unused):
        name = self.traps[pc]
        a, b, c, d = [u.reg_read(r) for r in REGS]
        sp = u.reg_read(UC_ARM_REG_SP)
        params = [self.get(sp + i * 4) for i in range(4)]
        rc = self.dispatch(name, a, b, c, d, params)
        u.reg_write(UC_ARM_REG_R0, rc & 0xFFFFFFFF)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return 0x123ABCDE
        if name == "GetModuleFileNameW":
            return self.write_wide(b, r"C:\Data\Tools\Probe.exe")
        if name == "GetSystemDirectoryW":
            return self.write_wide(a, r"C:\Windows\System32")
        if name == "GetTempPathW":
            return self.write_wide(b, r"C:\Temp")
        if name == "CreateFileW":
            assert self.string(a).endswith("LumiaQmiProbe-123abcde.txt")
            assert p[0] == 1 and b == 0x40000000
            return -1 if self.case == "no-file" else 42
        if name == "WriteFile":
            self.log.extend(self.u.mem_read(b, c))
            self.put(d, c)
            return 1
        if name in ["CloseHandle", "FlushFileBuffers"]:
            return 1
        if name == "OutputDebugStringA":
            self.debug.append(self.string(a, False))
            return 0
        if name == "GetLastError":
            return 5
        if name == "LoadLibraryExW":
            assert self.string(a) == r"C:\Windows\System32\qccium8960.dll"
            return 0 if self.case == "denied" else 0x4000
        if name == "GetProcAddress":
            fn = self.string(b, False)
            if self.case == "export" and fn == "qmi_client_init":
                return 0
            return self.trap(fn)
        if name == "qmi_client_get_service_list":
            lib, major, sid, maximum = struct.unpack("<4I", self.u.mem_read(a, 16))
            assert (
                lib == 4
                and major == (2 if sid == 9 else 1)
                and maximum == 16384
                and self.get(c) == 4
            )
            self.seen.append(sid)
            if self.case == "empty" or (sid == 33 and self.case == "no-imsa"):
                self.put(c, 0)
                self.put(d, 0)
                return -2
            self.put(b, sid)
            if self.case == "multiple":
                self.put(b + 20, sid + 100)
                self.put(c, 2)
                self.put(d, 2)
            else:
                self.put(c, 1)
                self.put(d, 1)
            return 0
        if name == "qmi_client_init":
            sid = self.get(b + 8)
            assert not c and not d and not p[0]
            if self.case == "no-open" or (
                self.case == "multiple" and self.get(a) < 100
            ):
                return -2
            assert self.get(a) % 100 == sid
            self.opens.append(sid)
            self.put(p[1], sid + 1000)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            sid = a - 1000
            assert (
                (sid, b) in QUERIES
                and c
                and d == 0
                and p[1:2] == [16384]
                and p[3] == 2000
            )
            self.requests.append((sid, b))
            if self.case == "timeout":
                return -3
            payload = response(sid, b)
            if self.case == "unsupported" or (
                self.case == "old-ims" and sid == 18 and b == 0x37
            ):
                payload = tlv(2, b"\1\0\x5e\0")
            if self.case == "sz":
                self.put(p[2], p[1] + 1)
                return 0
            if self.case == "bad":
                payload = b"\x02\x04\0\x01"
            if self.case == "missing":
                payload = tlv(0x11, word(2))
            if self.case == "duplicate":
                payload += tlv(2, bytes(4))
            if self.case == "no-voice" and sid == 33:
                payload = tlv(2, bytes(4))
            self.u.mem_write(p[0], payload)
            self.put(p[2], len(payload))
            return 0
        if name == "qmi_client_release":
            self.released.append(a - 1000)
            return -1 if self.case == "release-failed" else 0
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
            "WaitForSingleObject",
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
        if name == "ApplicationData.6":
            self.put(b, self.obj("Data"))
            return 0
        if name == "Data.12":
            self.put(b, self.obj("Folder"))
            return 0
        if name == "Folder.0":
            self.put(c, self.obj("Item"))
            return 0
        if name == "Item.12":
            self.write_wide(0x7001E000, r"C:\Data\Test\LocalState")
            self.put(b, 0x7001E000)
            return 0
        if name == "WindowsGetStringRawBuffer":
            self.put(b, len(self.string(a)))
            return a
        if name == "CreateThread":
            # Run the worker synchronously on a separate emulator stack before returning.
            self.worker = (c, d)
            self.u.emu_stop()
            return 0
        if name == "MessageDialog.7":
            self.msg = self.string(b)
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
        if self.app:
            save = self.u.context_save()
            out = 0x7001F000
            self.invoke(self.get(self.get(self.source) + 6 * 4), self.source, out)
            view = self.get(out)

            def method(n, *args):
                return self.invoke(self.get(self.get(view) + 4 * n), view, *args)

            assert (
                method(6, 0) == 0
                and method(7, self.obj("Window")) == 0
                and method(8, 0) == 0
            )
            method(9)
            ui = self.u.context_save()
            self.invoke(*self.worker, stack=STACK - 0x8000)
            self.u.context_restore(ui)
            self.u.reg_write(UC_ARM_REG_R0, 43)
            self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=1500000)
            assert self.u.reg_read(UC_ARM_REG_PC) == STOP
            method(10)
            self.u.context_restore(save)
            self.u.reg_write(UC_ARM_REG_R0, 0)
            self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=50000)
        assert self.exit is not None
        assert self.opens == self.released
        assert "PRIVATE" not in "".join(self.debug)
        return self.log.decode()


class Tests(unittest.TestCase):
    def test_control_and_faults(self):
        for case, code, indicator in [
            ("ok", 0, "imsa_voice_status=2"),
            ("denied", 10, "load_error=5"),
            ("export", 11, "missing_export="),
            ("empty", 12, "visible_services=0"),
            ("no-open", 13, "opened_clients=0"),
            ("timeout", 13, "transport_rc=-3"),
            ("unsupported", 14, "qmi_error=94"),
            ("sz", 13, "malformed=8"),
            ("bad", 13, "malformed=8"),
            ("missing", 13, "malformed=8"),
            ("duplicate", 13, "malformed=8"),
            ("no-voice", 0, "successful_gets=8"),
            ("multiple", 1, "successful_gets=8"),
            ("no-imsa", 0, "visible_services=5"),
            ("old-ims", 1, "successful_gets=7"),
            ("release-failed", 1, "stopped_after_release_error"),
            ("no-file", 15, ""),
        ]:
            with self.subTest(case=case):
                phone = Phone(case)
                log = phone.execute()
                self.assertEqual(phone.exit, code)
                self.assertIn(indicator, log)
                self.assertNotIn("PRIVATE", log)
                if case == "ok":
                    self.assertEqual(phone.requests, QUERIES)
                    self.assertEqual(phone.seen, [2, 3, 9, 1, 18, 33])
                    for item in [
                        "imsa_voice_rat=1",
                        "ims_volte_enabled=1",
                        "voice_dial_advertised=1",
                        "nas_lte_ims_voice_available=1",
                        "wds_get_current_settings_advertised=1",
                    ]:
                        self.assertIn(item, log)
                if case in ("unsupported", "no-imsa", "no-voice", "missing"):
                    self.assertNotIn("imsa_voice_status=", log)

    def test_ui(self):
        for case, checks in {
            "ok": ["Voice status 2", "IMSA GET OK/OK", "VoLTE flag 1", "Reg state 2"],
            "denied": ["Windows error 5", "Exit 10"],
            "export": ["Missing QMI function", "Exit 11"],
            "empty": ["Services 0/6", "Lookup DMS/IMS/IMSA -2/-2/-2"],
            "no-open": ["IMSA GET -/-", "Open -2"],
            "no-voice": ["Voice status ?", "IMSA GET OK/OK"],
            "no-imsa": ["DMS control OK", "IMSA unseen -/-", "0/0/-2"],
            "timeout": ["Transport -3", "IMSA GET T-3/T-3"],
            "unsupported": ["QMI 94", "IMS GET Q94/Q94"],
            "bad": ["IMSA GET bad/bad", "Exit 13"],
            "old-ims": ["IMS GET OK/Q94", "VoLTE flag ?", "IMSA GET OK/OK"],
            "no-file": ["No log. File error 5", "IMSA GET OK/OK"],
        }.items():
            with self.subTest(case=case):
                phone = Phone(case, True)
                log = phone.execute()
                self.assertNotIn("PRIVATE", phone.msg)
                for expected in checks:
                    self.assertIn(expected, phone.msg)
                if case != "no-file":
                    self.assertIn("[end]", log)
                    self.assertIn("LocalState", phone.msg)

    def test_appx(self):
        with zipfile.ZipFile(BUILD / "LumiaQmiProbe.appx") as z:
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
                        base64.b64encode(
                            hashlib.sha256(data[k : k + 65536]).digest()
                        ).decode()
                        for k in range(0, len(data), 65536)
                    ],
                )
            manifest = ET.fromstring(z.read("AppxManifest.xml"))
            self.assertEqual(manifest.find(".//{*}OSMinVersion").text, "6.3.1")
            self.assertEqual(
                manifest.find(".//{*}Identity").get("ProcessorArchitecture"), "arm"
            )
            p = pefile.PE(
                data=z.read(manifest.find(".//{*}Application").get("Executable"))
            )
            self.assertEqual(p.FILE_HEADER.Machine, 0x1C4)
            self.assertTrue(p.OPTIONAL_HEADER.DllCharacteristics & 0x1000)


if __name__ == "__main__":
    unittest.main()
