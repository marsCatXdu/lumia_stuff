"""0.20 ARM app. No radio, profiles, Windows APIs or files from a phone."""

import unittest

from test_arm import Phone, tlv
from test_calls import CNG, FILE, SYSTEM, Phone15
from test_idl import MBB
from test_status import OK, error
from test_stock import DLL, StockPhone
from test_watch import Watch

NAME = r"DRIVERS\qcmbb8960.sys"
LIST = (0x2A, tlv(16, b"\0"))


def listing(*ids):
    def row(i):
        return bytes([0, i, 7]) + b"PRIVATE"

    return OK + tlv(1, bytes([len(ids)]) + b"".join(map(row, ids)))


def get(i):
    return (0x2B, tlv(1, bytes([0, i])))


def profile(apn, ip=3):
    return (
        OK
        + tlv(0x11, bytes([ip]))
        + tlv(0x14, apn)
        + tlv(0x10, b"PRIVATE")
        + tlv(0x1B, b"PRIVATE-X")
        + tlv(0x1C, b"PRIVATE-Y")
    )


class Check(Watch):
    variant = "Fallback"
    names = (NAME,)

    def __init__(self, case="normal", app=True):
        assert app
        super().__init__(case)
        self.images = {NAME: b"PRIVATE" * 4000}
        self.files = []
        self.live = self.hash = None
        self.provider = False
        self.data = [
            listing(7, 1, 2),
            profile(b"PRIVATE-DATA", 0),
            profile(b"APN"),
            profile(b"iMs", 2),
        ]
        self.expect = [LIST, get(1), get(2), get(7)]
        self.buf = None

    def clean(self):
        if self.buf:
            assert not any(self.u.mem_read(self.buf, 16384))

    def dispatch(self, name, a, b, c, d, p):
        assert not name.startswith("Reg") and name != "DeviceIoControl"
        if (
            name == "LoadLibraryExW"
            and self.string(a) == SYSTEM + "bcrypt.dll"
            or name == "GetProcAddress"
            and a == CNG
            or name.startswith("BCrypt")
            or name == "CreateFileW"
            and b == 0x80000000
            or name in ("ReadFile", "CloseHandle")
            and a == FILE
        ):
            return Phone15.dispatch(self, name, a, b, c, d, p)
        if name == "qmi_client_send_raw_msg_sync":
            self.clean()
            assert a == 1001 and p[1] == 16384 and p[3] == 2000
            i = len(self.requests)
            req = (b, bytes(self.u.mem_read(c, d)))
            assert req == self.expect[i]
            self.requests.append(req)
            self.buf = p[0]
            self.clean()
            blob = self.data[i]
            self.u.mem_write(p[0], blob)
            self.put(p[2], 16385 if self.case == "oversize" and i == 1 else len(blob))
            return -3 if self.case == "timeout" and i == 1 else 0
        if name == "qmi_client_release":
            self.clean()
        return Phone.dispatch(self, name, a, b, c, d, p)


class StockCheck(StockPhone, Check):
    variant = "Fallback"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == CNG:
            return Check.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        expected, body = self.expect[len(self.frames)]
        assert (sid, msg) == (1, expected)
        return body

    def respond(self, sid, msg, request):
        return self.data[len(self.frames) - 1]


class FallbackTests(unittest.TestCase):
    def check(self, t, rc=0, opened=True):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("eight listed", t.dialogs[0])
        self.assertFalse(t.hash or t.live or t.provider)
        self.assertEqual(t.files, [] if t.case == "no-hash" else [NAME])
        for key in ("PRIVATE", "iMs", "OTHER.example", "apn.invalid"):
            self.assertNotIn(key, log + t.msg + "".join(t.debug))
        t.clean()
        self.assertEqual(t.opens, [1] if opened else [])
        self.assertEqual(t.released, t.opens)
        s = t.dialogs[-1]
        self.assertLessEqual(len(s.splitlines()), 11)
        self.assertLessEqual(max(map(len, s.splitlines())), 30)
        return s

    def test_screen(self):
        t = Check()
        s = self.check(t)
        self.assertEqual(t.requests, t.expect)
        self.assertEqual(
            s.splitlines(),
            [
                "925 SG MBB diff",
                "WDS 0.0  List OK 3",
                "P1 OK v4 other",
                "P2 OK v4v6 APN",
                "P7 OK v6 ims",
                "Rel 0  Exit 0",
            ],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the Singapore 925 broadband driver")
    def test_rm892_screen(self):
        # Actual membership and categories. The replies use invented data.
        class Handset(Check):
            def dispatch(self, name, a, b, c, d, p):
                rc = super().dispatch(name, a, b, c, d, p)
                if name == "qmi_client_get_service_list":
                    self.u.mem_write(b, bytes([1, 1, 16, 0]))
                return rc

        t = Handset()
        t.images[NAME] = MBB.read_bytes()
        t.expect = [LIST] + [get(i) for i in range(1, 6)]
        t.data = [listing(1, 2, 3, 4, 5), profile(b"PRIVATE", 0)] + [
            profile(b"APN")
        ] * 4
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "925 SG MBB same",
                "WDS 1.16  List OK 5",
                "P1 OK v4 other",
                "P2 OK v4v6 APN",
                "P3 OK v4v6 APN",
                "P4 OK v4v6 APN",
                "P5 OK v4v6 APN",
                "Rel 0  Exit 0",
            ],
        )
        self.assertEqual(t.requests, t.expect)

    def test_consent(self):
        for case in ("cancel", "back", "null", "stranger", "ui-error"):
            t = Check(case)
            t.execute()
            self.assertFalse(hasattr(t, "worker"))
            self.assertFalse(t.log or t.files or t.seen or t.opens or t.requests)

    def test_untrusted_list(self):
        for raw in (
            OK,
            OK + tlv(1, b"\1\0\2\2x"),
            listing(2, 2),
            OK + tlv(1, b"\1\1\2\0"),
            listing(1) + tlv(1, b"\0"),
            error(3) + tlv(1, b"\0"),
        ):
            t = Check()
            t.data = [raw]
            self.assertNotIn("List OK", self.check(t, 1))
            self.assertEqual(t.requests, [LIST])

    def test_coverage(self):
        for ids, read in (
            ([], []),
            ([255, 0, 31, 32, 254], [31, 32, 254]),
            (range(10, 0, -1), range(1, 9)),
        ):
            t = Check()
            t.expect = [LIST] + [get(i) for i in read]
            t.data = [listing(*ids)] + [profile(b"other") for i in read]
            s = self.check(t, int(len(ids) != len(read)))
            self.assertIn("List OK " + str(len(ids)), s)
            self.assertEqual(t.requests, t.expect)

    def test_labels(self):
        t = Check()
        t.data[1:] = [
            profile(b"aPn"),
            profile(b"apn.invalid"),
            profile(b"ims.example") + tlv(0x2F, b"\1"),
        ]
        s = self.check(t)
        self.assertIn("P1 OK v4v6 apn~", s)
        self.assertIn("P2 OK v4v6 other", s)
        self.assertIn("P7 OK v4v6 other off", s)
        t = Check()
        t.data[1:] = [OK, profile(b""), error(3) + tlv(0x14, b"APN")]
        s = self.check(t, 1)
        self.assertIn("P1 OK ? ?", s)
        self.assertIn("P2 OK v4v6 empty", s)
        self.assertIn("P7 Q3", s)
        self.assertNotIn("APN", s)

    def test_stop(self):
        for case in ("timeout", "oversize", "bad-frame"):
            t = Check(case)
            if case == "bad-frame":
                t.data[1] += tlv(0x14, b"APN")
            s = self.check(t, 1)
            self.assertEqual(t.requests, t.expect[:2])
            self.assertIn("P2 -", s)
            self.assertNotIn("APN", s)

    def test_independent_errors(self):
        for case, rc, contains in [
            ("access", 1, "MBB E5"),
            ("no-hash", 1, "MBB E127"),
            ("release-failed", 1, "Rel -1"),
            ("no-open", 13, "Open -2"),
            ("empty", 12, "Lookup -2"),
            ("export", 11, "Loader"),
            ("no-file", 15, "Exit 15"),
        ]:
            t = Check(case)
            opened = rc not in (11, 12, 13)
            s = self.check(t, rc, opened)
            self.assertIn(contains, s)
            self.assertEqual(t.requests, t.expect if opened else [])

    @unittest.skipUnless(
        DLL.is_file() and MBB.is_file(), "Prepare pinned 925 SG client and driver"
    )
    def test_stock(self):
        t = StockCheck("reply")
        t.images[NAME] = MBB.read_bytes()
        s = self.check(t)
        self.assertIn("MBB same", s)
        self.assertIn("P2 OK v4v6 APN", s)
        self.assertEqual(t.waits, [2000] * 4)
        self.assertEqual(
            [(sid, msg) for sid, msg, _ in t.frames], [(1, m) for m, _ in t.expect]
        )
