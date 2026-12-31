"""Test the 0.10 ARM application at both Windows and QCCI boundaries."""

import struct
import unittest

from test_arm import Phone, tlv
from test_routes import ALT, CELL, NAMES, NORMAL, Routes, record
from test_stock import DLL, StockPhone

OK = tlv(2, bytes(4))
FAIL = tlv(2, struct.pack("<HH", 1, 81)) + tlv(0xE0, b"\x05\0")
REQUESTS = [(0x2A, tlv(16, b"\0")), (0x2B, tlv(1, b"\0\1")), (0x2B, tlv(1, b"\0\2"))]
P2 = (
    OK
    + tlv(0x11, b"\3")
    + tlv(0x14, b"iMs")
    + tlv(0x1F, b"\1")
    + tlv(0x21, b"\0")
    + tlv(0x22, b"\1")
    + tlv(0x2F, b"\0")
)


class Comparison(Routes):
    variant = "Profiles"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.buffer = None
        self.api = []
        self.data = [
            tlv(1, b"\3\0\1\7PRIVATE\0\3\0\0\2\1y") + OK,
            OK + tlv(0x11, b"\0") + tlv(0x14, b"PRIVATE-DATA") + tlv(0x22, b"\0"),
            P2
            + tlv(0x10, b"PRIVATE-LABEL")
            + tlv(0x1B, b"PRIVATE-X")
            + tlv(0x1C, b"PRIVATE-Y"),
        ]

    def details(self, h, buf, n, level, direct):
        if not direct:
            return super().details(h, buf, n, level, False)
        assert self.session is None and self.get(n) == 1000 and self.get(buf) == 4
        name = self.string(h)
        self.direct.append(name)
        self.dirty.append(buf)
        if name == NAMES[1] or self.case == "reject-own":
            return 13003
        assert name == NORMAL
        self.u.mem_write(buf, record(ALT if self.case == "different" else NORMAL, CELL))
        return 0

    def clean(self):
        if self.buffer is not None:
            assert not any(self.u.mem_read(self.buffer, 16384))

    def dispatch(self, name, a, b, c, d, p):
        assert not name.startswith("Reg") and name not in [
            "DeviceIoControl",
            "ReadFile",
        ]
        if name == "LoadLibraryExW" and self.string(a).endswith("qccium8960.dll"):
            assert not self.initialized
            return Phone.dispatch(self, name, a, b, c, d, p)
        if name == "GetProcAddress" and a == 0x4000:
            fn = self.string(b, False)
            self.api.append(fn)
            if self.case == "missing" and fn == "qmi_client_init":
                return 0
            return Phone.dispatch(self, name, a, b, c, d, p)
        if name == "qmi_client_send_raw_msg_sync":
            self.clean()
            assert a == 1001 and p[1] == 16384 and p[3] == 2000
            assert not any(self.u.mem_read(p[0], 16384))
            self.buffer = p[0]
            actual = (b, bytes(self.u.mem_read(c, d)))
            i = len(self.requests)
            assert actual == REQUESTS[i]
            self.requests.append(actual)
            payload = self.data[i]
            self.u.mem_write(p[0], payload)
            self.put(p[2], 16385 if self.case == "size" and i == 2 else len(payload))
            return -3 if self.case == "timeout" and i == 2 else 0
        if name.startswith("qmi_client_"):
            if name == "qmi_client_release":
                self.clean()
            return Phone.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)


class StockComparison(StockPhone, Comparison):
    variant = "Profiles"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == 73:
            return Comparison.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        expected, body = REQUESTS[len(self.frames)]
        assert (sid, msg) == (1, expected)
        return body

    def respond(self, sid, msg, request):
        return self.data[len(self.frames) - 1]


class ProfileTests(unittest.TestCase):
    @unittest.skipUnless(DLL.is_file(), "Prepare RM-892 client")
    def test_stock(self):
        t = StockComparison("reply")
        log = t.execute()
        self.assertEqual(t.exit, 0)
        self.assertEqual(
            [(sid, msg) for sid, msg, _ in t.frames], [(1, 42), (1, 43), (1, 43)]
        )
        self.assertEqual(t.opens, [1])
        self.assertEqual(t.released, [1])
        self.assertEqual(t.waits, [2000] * 3)
        self.assertIn("P2 OK   APN=ims yes", t.msg)
        self.assertIn("CM Net/own C1/C1", t.msg)
        self.assertNotIn("PRIVATE", log)

    def check(self, t, rc=0, opened=True):
        log = t.execute()
        self.assertEqual(t.exit, rc)
        self.assertFalse(t.initialized)
        self.assertEqual(t.settings, [])
        self.assertEqual(t.requests, REQUESTS if opened else [])
        self.assertEqual(t.released, [1] if opened else [])
        if opened:
            self.assertEqual(t.seen, [1])
            self.assertEqual(
                t.api,
                [
                    "qmi_client_get_service_list",
                    "qmi_client_init",
                    "qmi_client_send_raw_msg_sync",
                    "qmi_client_release",
                ],
            )
        t.clean()
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertLessEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 29)
        for word in ("PRIVATE", "91919", "probe.invalid", "iMs", "e-ideas"):
            self.assertNotIn(word, t.msg + log + "".join(t.debug))
        return t.msg

    def test_rm892_screen(self):
        # Reproduce the observed classes. The APNs and profile list here
        # are synthetic, since neither was displayed by the device.
        t = Comparison("multiple")
        t.data[0] = tlv(1, b"\2\0\1\0\0\2\0") + OK
        for index, ip in ((1, 0), (2, 3)):
            t.data[index] = (
                OK
                + tlv(0x14, b"PRIVATE")
                + tlv(0x11, bytes([ip]))
                + b"".join(tlv(tag, b"\0") for tag in (0x1F, 0x21, 0x22, 0x2F))
            )
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 1.16   List OK",
                "Listed P1/P2 1/1",
                "P1 OK   APN=ims no",
                "PDP v4   Disabled 0",
                "PCO/DHCP/IM 0/0/0",
                "P2 OK   APN=ims no",
                "PDP v4v6   Disabled 0",
                "PCO/DHCP/IM 0/0/0",
                "CM Net/own C1/C1",
                "Dummy D13003",
                "Release 0   Exit 0",
            ],
        )

    def test_screen(self):
        t = Comparison()
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 0.0   List OK",
                "Listed P1/P2 1/1",
                "P1 OK   APN=ims no",
                "PDP v4   Disabled ?",
                "PCO/DHCP/IM ?/?/0",
                "P2 OK   APN=ims yes",
                "PDP v4v6   Disabled 0",
                "PCO/DHCP/IM 1/0/1",
                "CM Net/own C1/C1",
                "Dummy D13003",
                "Release 0   Exit 0",
            ],
        )
        self.assertEqual(t.direct, [NORMAL, NAMES[1]])
        self.assertEqual(t.queries, [NAMES[0]])
        self.check(Comparison(app=False))
        self.assertIn("WDS 1.16", self.check(Comparison("multiple")))

    def test_independent(self):
        t = Comparison()
        t.data[0] = tlv(1, b"\1\0\1\0") + OK
        t.data[2] = FAIL + tlv(0x14, b"ims")
        msg = self.check(t, 1)
        self.assertIn("Listed P1/P2 1/0", msg)
        self.assertIn("P2 Q81 X5", msg)
        self.assertNotIn("APN=ims yes", msg)
        for data, result in [
            (OK, "?"),
            (OK + tlv(0x14, b""), "empty"),
            (OK + tlv(0x14, b"ims.foo"), "no"),
            (OK + tlv(0x14, b"IMS"), "yes"),
        ]:
            t = Comparison()
            t.data = [FAIL, OK, data]
            msg = self.check(t, 1)
            self.assertIn("Listed P1/P2 ?/?", msg)
            self.assertIn("P2 OK   APN=ims " + result, msg)

    def test_list(self):
        for data in [
            b"",
            b"\1",
            b"\0x",
            b"\1\0\1\2x",
            b"\1\1\1\0",
            b"\2\0\1\0\0\1\0",
            b"\1\0\1\x33" + bytes(51),
        ]:
            t = Comparison()
            t.data[0] = OK + tlv(1, data)
            msg = self.check(t, 1)
            self.assertIn("List bad", msg)
            self.assertIn("Listed P1/P2 ?/?", msg)
            self.assertIn("P2 OK", msg)
        for data, result in [(b"\0", "0/0"), (b"\2\0\xff\0\0\2\0", "0/1")]:
            t = Comparison()
            t.data[0] = OK + tlv(1, data)
            self.assertIn("Listed P1/P2 " + result, self.check(t))

    def test_settings(self):
        for data in [
            b"",
            P2 + b"\1",
            P2 + b"\x31\x08\0",
            P2 + OK,
            P2 + tlv(0x14, b"ims"),
            tlv(0x14, b"ims"),
            OK + tlv(0x11, b"\4"),
            OK + tlv(0x14, bytes(151)),
            OK + tlv(0x22, b"\2"),
            OK + tlv(0x1F, b""),
            OK + tlv(0xE0, b"\0"),
        ]:
            t = Comparison()
            t.data[2] = data
            msg = self.check(t, 1)
            self.assertIn("P2 bad", msg)
            self.assertNotIn("APN=ims yes", msg)

    def test_errors(self):
        for case, line, rc in [
            ("missing", "export", 11),
            ("empty", "lookup -2", 12),
            ("no-open", "open -2", 13),
            ("denied", "load 5", 10),
        ]:
            t = Comparison(case)
            self.assertIn(line, self.check(t, rc, False))
        for case, line in [
            ("release-failed", "Release -1"),
            ("size", "P2 bad"),
            ("timeout", "P2 T-3"),
            ("reject-own", "Net/own C1/D13003"),
            ("different", "Net/own C1/C2"),
            ("init", "CM init failed"),
            ("close", "Close X13002"),
            ("load", "CM E5"),
            ("detail", "Net/own D13029/-"),
            ("no-file", "Exit 15"),
        ]:
            with self.subTest(case=case):
                t = Comparison(case)
                self.assertIn(line, self.check(t, 15 if case == "no-file" else 1))
