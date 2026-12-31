"""Probe 0.7 ARM binaries, with synthetic Windows directory results."""

import struct
import unittest

from test_arm import Phone, word

QMUX, IPC = 0x12418, 0x122008
PATHS = {r"\\.\QMUX\QmuxDevice": QMUX, r"\\.\IPC": IPC}
IDS = [18, 33, 40, 770, 42, 36, 9, 3, 5, 1, 2]
LOOKUPS = [(s, d) for s in IDS for d in (QMUX, IPC) if d != QMUX or s != 770]
# Deliberately synthetic versions and node IDs. None are handset readings.
VERSIONS = {
    18: (1, 7),
    33: (1, 2),
    9: (2, 15),
    3: (1, 52),
    1: (1, 40),
    5: (1, 12),
    2: (1, 17),
}
SERVERS = [
    (18, 1, 0, 49081),
    (33, 1, 0, 49082),
    (40, 1, 1, 49083),
    (770, 1, 1, 49084),
    (9, 1, 4, 49085),
    (9, 2, 3, 49086),
    (3, 1, 2, 49087),
]


class Catalogue(Phone):
    variant = "Catalog"

    def __init__(self, case="normal", app=True):
        super().__init__(case, app)
        self.current = None
        self.calls = []
        self.last_error = 0

    def lookup(self, code, request, capacity):
        sid = int.from_bytes(request[:4], "little")
        if code == QMUX:
            if self.case == "bad-version" and sid == 18:
                return b"\1", 0
            if self.case == "no-major" and sid == 18:
                return b"\0\0\2\0", 0
            return struct.pack("<HH", *VERSIONS.get(sid, (0, 0))), 0
        hits = [
            struct.pack("<4I", *s)
            for s in SERVERS
            if s[0] == sid and s[1] == (2 if sid == 9 else 1)
        ]
        if not hits or (self.case == "missing" and sid == 33):
            return b"", 1168
        if sid == 33:
            if self.case == "access":
                return b"", 5
            if self.case == "short":
                return word(1), 0
            if self.case == "count":
                return word(1) + word(2) + hits[0], 0
            if self.case == "wrong":
                return word(1) + word(1) + word(18) + hits[0][4:], 0
            if self.case == "major":
                return word(1) + word(1) + word(33) + word(2) + hits[0][8:], 0
            if self.case == "over":
                return word(9) + word(9), 0
            if self.case == "multiple":
                hits = hits * 9
        return word(len(hits)) + word(min(8, len(hits))) + b"".join(hits[:8]), 0

    def dispatch(self, name, a, b, c, d, p):
        if name == "CreateFileW" and self.string(a) in PATHS:
            assert self.current is None and (b, c, d) == (0x80000000, 3, 0)
            assert p[:3] == [3, 0x80, 0]
            if self.case == "blocked":
                self.last_error = 5
                return -1
            self.current = PATHS[self.string(a)]
            return 91
        if name == "DeviceIoControl":
            assert a == 91 and b == self.current and p[3] == 0
            sid = self.get(c)
            assert (sid, b) in LOOKUPS
            req = bytes(self.u.mem_read(c, d))
            assert req == (
                struct.pack("<II", sid, 0)
                if b == QMUX
                else struct.pack("<4I", sid, 2 if sid == 9 else 1, 255, 8)
            )
            assert p[1] == (4 if b == QMUX else 136)
            self.calls.append((sid, b))
            output, self.last_error = self.lookup(b, req, p[1])
            assert len(output) <= p[1]
            self.put(p[2], len(output))
            if output:
                self.u.mem_write(p[0], output)
            return int(not self.last_error)
        if name == "GetLastError" and (self.last_error or self.case == "close-error"):
            return self.last_error
        if name == "CloseHandle" and a == 91:
            assert self.current
            self.current = None
            if self.case == "close-error":
                self.last_error = 0
                return 0
            return 1
        if name in ("WriteFile", "FlushFileBuffers"):
            assert a == 42
        assert name not in ("LoadLibraryExW", "GetProcAddress", "ReadFile")
        return super().dispatch(name, a, b, c, d, p)


class CatalogTests(unittest.TestCase):
    def test_app_and_console(self):
        for app in [False, True]:
            phone = Catalogue(app=app)
            log = phone.execute()
            self.assertEqual(phone.exit, 0)
            self.assertFalse(phone.current)
            self.assertEqual(phone.calls, LOOKUPS)
            self.assertIn("qmux_minor=52", log)
            self.assertIn("service=770\r\nqmux_skipped", log)
            self.assertNotIn("4908", log + phone.msg)
            self.assertNotIn("qmi_result", log)
            if app:
                self.assertEqual(len(phone.dialogs), 1)
                self.assertEqual(len(phone.msg.splitlines()), 12)
                self.assertLessEqual(max(map(len, phone.msg.splitlines())), 28)
                for row in [
                    "IMS   1.7   N0",
                    "IMSA   1.2   N0",
                    "DCM   n/a   N1",
                    "VOICE   2.15   N3",
                    "WDS   1.40   -",
                    "PDC   0.0   -",
                ]:
                    self.assertIn(row, phone.msg)

    def test_distinguish_absent_unknown_and_failed(self):
        for case, code, row in [
            ("multiple", 0, "IMSA   1.2   N0+"),
            ("blocked", 12, "IMSA   E5   E5"),
            ("close-error", 12, "IMSA   E13   E13"),
            ("missing", 1, "IMSA   1.2   -"),
            ("access", 1, "IMSA   1.2   E5"),
            ("bad-version", 1, "IMS   E13   N0"),
            ("no-major", 1, "IMS   E13   N0"),
            ("no-file", 15, "Log 5"),
            *(
                (case, 1, "IMSA   1.2   E13")
                for case in ("short", "count", "wrong", "major", "over")
            ),
        ]:
            with self.subTest(case=case):
                p = Catalogue(case)
                p.execute()
                self.assertEqual(p.exit, code)
                self.assertIn(row, p.msg)
                self.assertIsNone(p.current)
                self.assertEqual(p.calls, [] if case == "blocked" else LOOKUPS)
