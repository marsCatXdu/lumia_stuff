"""Exercise the ARM build with anonymous synthetic connections and a fake registry."""

import struct
import unittest
import uuid

from test_arm import Phone, word
from test_host import EXPORTS, NAMES

KEY = r"Software\Microsoft\Cellular\MVSettings\IMSISpecific\Default\CellUX"
SETTINGS = ["ShowVoLTEToggle", "VoLTEStatus"]
SYMS = EXPORTS + [
    "CmGetConnectionDetailsByHandleWithDetailsLevel",
    "CmGetConnectionDetailsByName",
]
CELL = uuid.UUID("f9a53167-4016-4198-9b41-86d9522dc019").bytes_le
WIFI = uuid.UUID("8568b401-858e-4b7b-b3df-0fd4927f131b").bytes_le
NORMAL = "PRIVATE_DEFAULT"
ALT = "PRIVATE_SECOND"


def record(name, kind):
    raw = (name + "\0").encode("utf-16le")
    return word(4) + raw.ljust(0x314, b"\0") + kind + bytes(1000 - 0x328)


class Routes(Phone):
    variant = "Routes"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.symbols = []
        self.settings = []
        self.starts = 0
        self.queries = []
        self.direct = []
        self.handles = []
        self.last = 5
        self.initialized = False
        self.session = None
        self.dirty = []
        self.uses = []

    def details(self, h, buffer, length, level, direct):
        assert self.get(length) == 1000 and bytes(
            self.u.mem_read(buffer, 1000)
        ) == word(4) + bytes(996)
        self.dirty.append(buffer)
        n = self.starts - 1
        if direct:
            assert self.session is None
            name = self.string(h)
            self.direct.append(name)
            assert name == NAMES[n]
            if self.case == "direct" and n == 2:
                self.u.mem_write(buffer, record(ALT, CELL))
                return 0
            self.u.mem_write(buffer, record("PRIVATE_FAILURE", WIFI))
            return 13003 if self.case == "phone09" else 13012
        assert h == self.handles[-1] and self.session and level in (0, 1)
        self.uses.append((n, level))
        if self.case == "detail" or self.case == "basic" and level == 1:
            self.u.mem_write(buffer, record("PRIVATE_FAILURE", WIFI))
            self.put(length, 11)
            return 13029
        assert level == (0 if self.case == "basic" else 1)
        kind = CELL
        name = NORMAL
        if self.case in ("split", "direct") and n in (2, 3):
            name = ALT
        if self.case == "wifi" and n == 2:
            kind = WIFI
        if self.case == "change" and n == 4:
            kind = bytes([42]) * 16
        if self.case == "empty":
            name = ""
        if self.case == "zero":
            kind = bytes(16)
        if self.case == "long":
            name = "A" * 64 + str(n)
        if self.case == "short":
            self.put(length, 790)
        if self.case == "large":
            self.put(length, 1024)
        self.u.mem_write(buffer, record(name, kind))
        if self.case == "wrong-version":
            self.put(buffer, 3)
        return 0

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetLastError":
            return self.last
        if name == "RegGetValueW":
            assert a == 0x80000002 and self.string(b) == KEY and d == 0x20000010
            key = self.string(c)
            assert key == SETTINGS[len(self.settings)] and self.get(p[2]) == 4
            self.settings.append(key)
            if self.case == "flag-denied":
                return 5
            if self.case in ("flag-absent", "phone09"):
                return 2
            self.put(p[0], 1 if self.case == "flag-type" else 4)
            self.put(
                p[1],
                int(key == SETTINGS[0]) if self.case != "flag-unexpected" else 919191,
            )
            return 0
        if name == "LoadLibraryExW":
            assert self.string(a) == r"C:\Windows\System32\CmNet.dll" and b == c == 0
            return 0 if self.case == "load" else 73
        if name == "GetProcAddress":
            assert a == 73
            symbol = self.string(b, False)
            assert symbol in SYMS
            self.symbols.append(symbol)
            if self.case == "export" and symbol == SYMS[-1]:
                self.last = 127
                return 0
            return self.trap(symbol)
        if name == "CmApiInit":
            assert self.symbols == SYMS and not self.initialized
            self.initialized = self.case != "init"
            return int(self.initialized)
        if name == "CmCreateSession":
            assert self.initialized and self.session is None
            self.starts += 1
            if self.case == "session":
                return 0
            self.session = 100 + self.starts
            return self.session
        if name == "CmSetRequirements":
            assert a == self.session and c == 20
            assert struct.unpack("<5I", self.u.mem_read(b, c)) == (4, 1, 3, 2, 1)
            return 13006 if self.case == "req" else 0
        if name == "CmGetFirstCandidateConnection":
            assert a == self.session and c == 0 and not self.get(d)
            label = self.string(b)
            assert label == NAMES[len(self.queries) % 4]
            self.queries.append(label)
            val = 919191 if self.case == "split" else 919191 + len(self.queries)
            if self.case == "no-handle":
                val = 0
            self.handles.append(val)
            self.put(d, val)
            return 13012 if self.case == "first" else 0
        if name in SYMS[-2:]:
            assert self.initialized
            return self.details(a, b, c, d, name == SYMS[-1])
        if name == "CmCloseSession":
            assert self.session == a
            self.session = None
            return 13002 if self.case == "close" else 0
        if name == "CmApiDeinit":
            assert self.initialized and not self.session
            for addr in self.dirty:
                assert not any(self.u.mem_read(addr, 1000))
            self.initialized = False
            return 0
        assert not name.startswith(("Reg", "Cm", "qmi_")) and name not in (
            "DeviceIoControl",
            "ReadFile",
        )
        if name in ("WriteFile", "FlushFileBuffers"):
            assert a == 42
        return super().dispatch(name, a, b, c, d, p)


class RouteTests(unittest.TestCase):
    def checked(self, p, rc=0):
        log = p.execute()
        self.assertFalse(p.initialized)
        self.assertIsNone(p.session)
        self.assertEqual(p.exit, rc)
        self.assertEqual(p.settings, SETTINGS)
        if p.app:
            self.assertEqual(len(p.dialogs), 1)
            self.assertLessEqual(len(p.msg.splitlines()), 12)
            self.assertLessEqual(max(map(len, p.msg.splitlines())), 28)
        for field in [
            "PRIVATE",
            "91919",
            "probe.invalid",
            "IMSISpecific",
            "47891",
            "f9a53167",
        ]:
            self.assertNotIn(field, p.msg + log + "".join(p.debug))
        return p.msg

    def test_rm892_screen(self):
        p = Routes("phone09")
        self.assertEqual(
            self.checked(p).splitlines(),
            [
                "CM OK    Exit 0",
                "First / Direct",
                "Net   C1 / D13003",
                "Dummy   C1 / D13003",
                "IMS v4   C1 / D13003",
                "IMS v6   C1 / D13003",
                "Net again   C1",
                "C cell   W WiFi   O other",
                "Same # = same entry key",
                "Default toggle  absent",
                "Default status  absent",
            ],
        )

    def test_equal_names_different_handles(self):
        for app in (True, False):
            p = Routes(app=app)
            msg = self.checked(p)
            self.assertEqual(p.queries, NAMES + [NAMES[0]])
            self.assertEqual(len(set(p.handles)), 5)
            self.assertEqual(p.direct, NAMES)
            if app:
                self.assertEqual(
                    msg.splitlines(),
                    [
                        "CM OK    Exit 0",
                        "First / Direct",
                        "Net   C1 / D13012",
                        "Dummy   C1 / D13012",
                        "IMS v4   C1 / D13012",
                        "IMS v6   C1 / D13012",
                        "Net again   C1",
                        "C cell   W WiFi   O other",
                        "Same # = same entry key",
                        "Default toggle  1",
                        "Default status  0",
                    ],
                )

    def test_compare(self):
        for case, line in [
            ("split", "IMS v6   C2 / D13012"),
            ("change", "Net again   O2"),
            ("wifi", "IMS v4   W2"),
            ("direct", "IMS v4   C2 / C2"),
            ("basic", "IMS v6   C1*"),
            ("flag-absent", "Default status  absent"),
            ("flag-type", "Default toggle  E13"),
            ("flag-denied", "Default toggle  E5"),
            ("flag-unexpected", "Default status  other"),
        ]:
            with self.subTest(case=case):
                p = Routes(case)
                self.assertIn(line, self.checked(p))
                if case == "split":
                    self.assertEqual(len(set(p.handles)), 1)
                if case == "basic":
                    self.assertEqual(len(p.uses), 10)

    def test_errors(self):
        for case, line in [
            ("load", "CM E5"),
            ("export", "CM E127"),
            ("init", "init failed"),
            ("session", "Net   E5"),
            ("req", "Net   R13006"),
            ("no-handle", "H13"),
            ("first", "F13012"),
            ("detail", "D13029"),
            ("close", "Close X13002"),
            *(
                (k, "Net   V13")
                for k in ("short", "wrong-version", "empty", "zero", "long", "large")
            ),
        ]:
            with self.subTest(case=case):
                p = Routes(case)
                self.assertIn(line, self.checked(p, 1))
                if case == "close":
                    self.assertEqual((p.queries, p.direct), (["Internet"], []))
                if case in ("first", "no-handle"):
                    self.assertFalse(p.uses)
        self.assertIn("Exit 15", self.checked(Routes("no-file"), 15))
