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
    (3, 0x73),
    (3, 0x34),
    (9, 0x1E),
    (9, 0x41),
    (9, 0x41),
    (9, 0x41),
    (1, 0x1E),
    (1, 0x22),
    (1, 0x2D),
    (18, 0x25),
    (18, 0x26),
    (18, 0x29),
    (18, 0x37),
    (18, 0x1E),
    (18, 0x31),
    (18, 0x34),
    (33, 0x20),
    (33, 0x21),
    (33, 0x1E),
]
SELECTOR = b"\x18\x01\x00\x01"


TTY = bytes.fromhex("13 01 00 01")
RUNTIME = bytes.fromhex("10 04 00 08 0c 01 00")


def expected_payload(sid, msg, voice_index):
    if (sid, msg) == (9, 0x41):
        return (SELECTOR, TTY, TTY + SELECTOR)[voice_index]
    if (sid, msg) == (1, 0x2D):
        return RUNTIME
    return b""


def word(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


def tlv(tag, data):
    return struct.pack("<BH", tag, len(data)) + data


def response(sid, msg, request=b""):
    ok = tlv(2, bytes(4))
    if sid == 2:
        return ok + tlv(1, b"PRIVATE-REVISION")
    if sid == 3 and msg == 0x73:
        return ok + tlv(0x10, struct.pack("<BQ", 8, 3))
    if sid == 3 and msg == 0x34:
        return ok + tlv(0x18, word(2))
    if sid == 3:
        return (
            ok
            + tlv(0x11, b"PRIVATE-CELL")
            + tlv(0x14, b"\2\2\1")
            + tlv(0x21, b"\1")
            + tlv(0x29, b"\1")
            + tlv(0x2A, word(1))
            + tlv(0x38, word(3))
        )
    if sid == 9 and msg == 0x41:
        return (
            ok
            + (tlv(0x13, b"\1") if TTY in request else b"")
            + (tlv(0x17, b"\3") if SELECTOR in request else b"")
        )
    if sid == 1 and msg == 0x2D:
        return (
            ok
            + tlv(0x14, b"ImS")
            + tlv(0x22, b"\1")
            + tlv(0x23, b"\x01" + b"1234")
            + tlv(0x2C, b"\1")
            + tlv(0x2E, b"\x01" + b"PRIVATE-PROXY-IP")
        )
    if sid == 1 and msg == 0x22:
        return ok + tlv(1, b"\2\0")
    if msg == 0x1E:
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

    variant = "Legacy"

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
        self.dialogs = []
        self.history = []
        self.old_index = 0
        self.old_reads = []
        name = "LumiaQmiProbe" + self.variant + ("App" if app else "")
        self.pe = pefile.PE(str(BUILD / (name + ".exe")))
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
        if name in ("FindFirstFileExW", "FindNextFileW"):
            if name == "FindFirstFileExW":
                assert (
                    self.string(a)
                    == r"C:\Data\Test\LocalState\LumiaQmiProbe-????????.txt"
                )
                self.old_index = 0
                info = c
            else:
                assert a == 48
                self.old_index += 1
                info = b
            if self.old_index >= len(self.history):
                return -1 if name == "FindFirstFileExW" else 0
            fname, stamp, content, attrs = self.history[self.old_index]
            self.u.mem_write(info, bytes(592))
            self.put(info, attrs)
            self.put(info + 20, stamp)
            self.put(info + 32, len(content))
            self.write_wide(info + 44, fname)
            return 48 if name == "FindFirstFileExW" else 1
        if name == "FindClose":
            assert a == 48
            return 1
        if name == "ReadFile":
            assert a == 49 and 0 < c <= 8192
            self.u.mem_write(b, self.history[self.old_index][2])
            self.put(d, c)
            return 1
        if name == "CreateFileW" and b == 0x80000000:
            assert p[0] == 3
            fname = self.history[self.old_index][0]
            assert self.string(a) == "C:\\Data\\Test\\LocalState\\" + fname
            self.old_reads.append(fname)
            return 49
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
                and self.get(c) == 8
            )
            self.seen.append(sid)
            if self.case == "empty" or (sid == 33 and self.case == "no-imsa"):
                self.put(c, 0)
                self.put(d, 0)
                return -2
            self.put(b, 0x100)
            self.put(b + 4, sid)
            if self.case in ("multiple", "two-routes", "same-family", "both-failed"):
                self.put(b + 20, 0x100 if self.case == "same-family" else 0x100101)
                self.put(b + 24, sid + 100)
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
                self.case == "multiple" and self.get(a + 4) < 100
            ):
                return -2
            assert self.get(a + 4) % 100 == sid
            self.alternate = self.get(a + 4) >= 100
            self.opens.append(sid)
            self.put(p[1], sid + 1000)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            sid = a - 1000
            assert (
                (sid, b) in QUERIES
                and c
                and bytes(self.u.mem_read(c, d))
                == expected_payload(sid, b, self.requests.count((9, 0x41)))
                and p[1:2] == [16384]
                and p[3] == 2000
            )
            self.requests.append((sid, b))
            if self.case == "timeout":
                return -3
            request = bytes(self.u.mem_read(c, d))
            payload = response(sid, b, request)
            if self.case == "legacy":
                # Synthetic follow-up. Preserve the old negatives on D alone.
                if (sid, b) == (9, 0x41):
                    payload = (
                        tlv(2, b"\1\0\1\0")
                        if request == SELECTOR
                        else tlv(2, bytes(4)) + tlv(0x13, b"\3")
                    )
                if (sid, b) == (3, 0x4D):
                    payload = payload.replace(tlv(0x2A, word(1)), tlv(0x2A, word(3)))
                if (sid, b) == (1, 0x2D):
                    payload = (
                        tlv(2, bytes(4))
                        + tlv(0x14, b"PRIVATE.APN")
                        + tlv(0x23, b"\0")
                        + tlv(0x2E, b"\1")
                    )
            if self.case == "isolated" and (sid, b) == (9, 0x41):
                if request == SELECTOR:
                    payload = tlv(2, bytes(4)) + tlv(0x17, b"\0")
                if request == TTY + SELECTOR:
                    payload = tlv(2, b"\1\0\1\0")
            if self.case == "down" and (sid, b) == (1, 0x2D):
                payload = tlv(2, b"\1\0\x0f\0") + tlv(0x14, b"ims")
            if self.case == "unsupported" or (
                self.case == "old-ims" and sid == 18 and b == 0x37
            ):
                payload = tlv(2, b"\1\0\x5e\0")
            if self.case in ("mixed", "two-routes") and not self.alternate:
                error = 0
                if b == 0x1E:
                    error = 71
                elif sid in (18, 33):
                    error = 213 if b == 0x37 else 3
                if error:
                    payload = tlv(2, struct.pack("<HH", 1, error))
            if self.case == "both-failed":
                # Stress both routes with synthetic failures. Results for the
                # new 0.3 requests are deliberately hypothetical.
                if sid in (18, 33):
                    error = 213 if b in (0x37, 0x1E, 0x31, 0x34) else 3
                elif b == 0x1E or (sid, b) == (3, 0x73):
                    error = 71
                elif sid == 9:
                    error = 1
                elif (sid, b) in ((1, 0x2D), (3, 0x34)):
                    error = 15
                else:
                    error = 0
                if error:
                    payload = tlv(2, struct.pack("<HH", 1, error))
                if (sid, b) == (3, 0x4D):
                    payload = payload.replace(tlv(0x2A, word(1)), tlv(0x2A, word(3)))
            if self.case == "extended" and sid == 18 and b == 0x29:
                payload = (
                    tlv(2, struct.pack("<HH", 1, 54))
                    + tlv(0x10, b"\x02")
                    + tlv(0x11, b"PRIVATE-DETAIL")
                )
            if self.case == "short-pref" and (sid, b) == (3, 0x73):
                payload = tlv(2, bytes(4)) + tlv(0x10, b"\x08\x00")
            if self.case == "zero-pref" and (sid, b) == (3, 0x73):
                payload = tlv(2, bytes(4)) + tlv(0x10, struct.pack("<BQ", 8, 0))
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
            self.dialogs.append(self.string(b))
            self.msg = "\n".join(self.dialogs)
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
        self.u.emu_start(entry, STOP, count=getattr(self, "budget", 3000000))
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
            if hasattr(self, "worker"):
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
            ("sz", 13, "malformed=21"),
            ("bad", 13, "malformed=21"),
            ("missing", 13, "malformed=21"),
            ("duplicate", 13, "malformed=21"),
            ("no-voice", 0, "successful_gets=21"),
            ("multiple", 1, "successful_gets=21"),
            ("no-imsa", 0, "visible_services=5"),
            ("old-ims", 1, "successful_gets=20"),
            ("release-failed", 1, "stopped_after_release_error"),
            ("no-file", 15, ""),
            ("two-routes", 1, "opened_clients=8"),
            ("same-family", 0, "opened_clients=6"),
            ("short-pref", 0, "unexpected_width=2"),
            ("zero-pref", 0, "nas_prefer_ims_voice=0"),
            ("extended", 1, "ims_error_tlv16=2"),
        ]:
            with self.subTest(case=case):
                phone = Phone(case)
                log = phone.execute()
                self.assertEqual(phone.exit, code)
                self.assertIn(indicator, log)
                self.assertNotIn("PRIVATE", log)
                if case in ("two-routes", "same-family"):
                    self.assertEqual(
                        phone.requests,
                        QUERIES + (QUERIES[11:] if case == "two-routes" else []),
                    )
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
            "ok": [
                "Voice 2/1",
                "IMSA 0.0 OK/OK",
                "VoLTE 1",
                "State 2",
                "Pref 3/?/3   T field 0/1/1",
                "RAT 8   V/S 1/1",
                "P-CSCF v4/v6 1/1",
                "APN=ims 1   PCO 1   IM 1",
                "NAS OK/OK/OK   Svc 2",
                "Voice D/T/TD OK/OK/OK",
                "WDS OK/OK   Link 2",
                "P/M OK/OK",
                "SMS 3",
                "LTE 2   V/I/D 1/1/1",
            ],
            "denied": ["Windows error 5", "Exit 10"],
            "export": ["Missing QMI function", "Exit 11"],
            "empty": ["Services 0/6", "Lookup DMS/IMS/IMSA -2/-2/-2"],
            "no-open": ["Open -2", "Exit 13"],
            "no-voice": ["Voice ?/?", "IMSA 0.0 OK/OK"],
            "no-imsa": ["DMS OK", "IMSA - -/-"],
            "timeout": ["IMSA 0.0 T-3/T-3"],
            "unsupported": ["Caps I/A Q94/Q94"],
            "bad": ["IMSA 0.0 bad/bad", "Exit 13"],
            "old-ims": ["IMS 0.0 OK/OK/OK/Q94", "VoLTE ?", "IMSA 0.0 OK/OK"],
            "no-file": ["No log. File error 5", "IMSA 0.0 OK/OK"],
            "two-routes": [
                "IMS 0.0 Q3/Q3/Q3/Q213",
                "Alt IMS 1.16 OK/OK/OK/OK",
                "Alt IMSA 1.16 OK/OK",
                "VoLTE ?  Reg ?  Voice ?/?",
                "VoLTE 1  State 2  Voice 2/1",
            ],
            "mixed": [
                "Caps V/W Q71/Q71",
                "IMS 0.0 Q3/Q3/Q3/Q213",
                "IMSA 0.0 Q3/Q3",
                "Voice D/T/TD OK/OK/OK",
            ],
            "both-failed": [
                "LTE 2   V/I/D 1/1/3",
                "Voice D/T/TD Q1/Q1/Q1",
                "Pref ?/?/?   T field ?/?/?",
                "GETs OK 3   Replies 31",
                "Caps I/A Q213/Q213 | Q213/Q213",
                "P/M Q213/Q213",
                "Alt P/M Q213/Q213",
                "P-CSCF v4/v6 ?/?",
                "VoLTE ?  Reg ?  Voice ?/?",
            ],
            "legacy": [
                "Voice D/T/TD Q1/OK/OK",
                "Pref ?/?/?   T field ?/1/1",
                "APN=ims 0   PCO ?   IM ?",
                "P-CSCF v4/v6 0/?",
                "LTE 2   V/I/D 1/1/3",
            ],
            "isolated": ["Pref 0/?/?   T field 0/1/?"],
            "down": ["WDS OK/Q15", "APN=ims ?   PCO ?   IM ?", "P-CSCF v4/v6 ?/?"],
            "short-pref": ["RAT ?   V/S ?/?"],
            "zero-pref": ["RAT 8   V/S 0/0"],
        }.items():
            with self.subTest(case=case):
                phone = Phone(case, True)
                log = phone.execute()
                self.assertNotIn("PRIVATE", phone.msg)
                self.assertNotIn("PRIVATE", log)
                if case in ("both-failed", "two-routes", "legacy"):
                    self.assertEqual(len(phone.dialogs), 2)
                    for page in phone.dialogs:
                        self.assertLessEqual(len(page.splitlines()), 12)
                        self.assertLessEqual(max(map(len, page.splitlines())), 32)
                for expected in checks:
                    self.assertIn(expected, phone.msg)
                if case != "no-file":
                    self.assertIn("[end]", log)
                    self.assertIn("LocalState", phone.msg)

    def test_previous_report(self):
        header = b"LumiaQmiProbe 0.1 | WP8.1 ARM | GET only | decimal\r\n[queries]\r\n"

        def old(codes):
            report = header
            for name, code in zip(("NAS", "VOICE", "WDS"), codes):
                report += f"{name}\r\nqmi_result={int(bool(code))}\r\nqmi_error={code}\r\n".encode()
            return (
                report + b"IMS\r\nqmi_result=1\r\nqmi_error=3\r\n[summary]\r\n[end]\r\n"
            )

        phone = Phone("ok", True)
        phone.history = [
            ("LumiaQmiProbe-aabbccdd.txt", 1, old([71, 71, 0]), 0),
            ("LumiaQmiProbe-0123abcd.txt", 3, old([0, 71, 71]), 0),
            ("LumiaQmiProbe-00000001.txt", 4, old([0, 0, 0])[:-5], 0),
            ("LumiaQmiProbe-00000002.txt", 5, old([0, 0, 0]), 0x400),
            ("LumiaQmiProbe-00000003.txt", 6, b"PRIVATE" * 1200, 0),
            (
                "LumiaQmiProbe-00000004.txt",
                8,
                old([0, 0, 0]).replace(b"0.1 |", b"0.2 |"),
                0,
            ),
            ("LumiaQmiProbe-ABCDEFGH.txt", 10, old([0, 0, 0]), 0),
        ]
        phone.execute()
        self.assertIn("0.1 N/V/W OK/Q71/Q71", phone.dialogs[1])
        self.assertEqual(phone.old_reads, [phone.history[i][0] for i in [0, 1, 2, 5]])
        self.assertNotIn("PRIVATE", phone.msg)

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
            self.assertEqual(manifest.find(".//{*}Identity").get("Version"), "0.35.0.0")
            self.assertEqual(
                z.read("LumiaQmiProbeApp.exe"),
                (BUILD / "LumiaQmiProbeApp.exe").read_bytes(),
            )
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
