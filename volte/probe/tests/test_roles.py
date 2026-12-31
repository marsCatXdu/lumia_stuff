"""0.11 ARM test fixtures. All strings and configuration records are synthetic."""

import unittest
import uuid

from test_arm import tlv, word
from test_config import READY, client, provider, server, wide
from test_mapping import IMS, INTERNET, UT
from test_profiles import FAIL, OK, REQUESTS, Comparison
from test_routes import NORMAL, WIFI, record
from test_stock import DLL, StockPhone

PLAN = REQUESTS[1:] + [(0x2C, tlv(1, b"\0")), (0x85, b""), (0x49, tlv(1, bytes(2)))]
CONFIG = "CmGetConnectionConfig"


def config(apn, guid=INTERNET):
    raw = bytearray(0x418)
    raw[:4] = word(4)
    raw[0x154:0x15C] = word(0x2C0) + word(2)
    raw[0x164:0x1E4] = wide(apn)[:128].ljust(128, b"\0")
    raw[0x200:0x210] = wide("PRIVATE")
    raw[0x3FC:0x40C] = guid.bytes_le
    return bytes(raw)


def profile(apn, ip):
    return OK + tlv(0x14, apn) + tlv(0x11, bytes([ip])) + tlv(0x1B, b"PRIVATE")


def attach(apn, ip=0):
    return OK + tlv(0x10, apn) + tlv(0x11, bytes([ip])) + tlv(0x12, b"\1")


class RolePhone(Comparison):
    variant = "Roles"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.data = [
            profile(b"SUNsurf", 0),
            profile(b"miworld", 3),
            profile(b"sunsurf", 0),
            attach(b"SunSurf"),
            tlv(1, b"\1") + OK,
        ]
        self.blob = config("sunsurf")
        self.address = None
        self.export = False

    def details(self, h, buf, n, level, direct):
        if self.case == "wireless" and not direct:
            self.u.mem_write(buf, record(NORMAL, WIFI))
            return 0
        return super().details(h, buf, n, level, direct)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == 73 and self.string(b, False) == CONFIG:
            assert not self.export
            self.export = True
            if self.case == "no-config":
                self.last = 127
                return 0
            return self.trap(CONFIG)
        if name == CONFIG:
            assert self.initialized and not self.session and self.address is None
            assert self.string(a) == NORMAL and self.direct == [NORMAL]
            assert self.get(c) == 0x418
            assert self.u.mem_read(b, 0x418) == word(4) + bytes(0x414)
            self.address = b
            self.u.mem_write(b, self.blob)
            self.put(c, 0x417 if self.case == "truncated" else 0x418)
            return 5 if self.case == "denied-config" else 0
        if name == "CmApiDeinit" and self.address:
            assert not any(self.u.mem_read(self.address, 0x418))
        if name == "qmi_client_send_raw_msg_sync":
            self.clean()
            assert not self.initialized and a == 1001 and p[1] == 16384 and p[3] == 2000
            assert not any(self.u.mem_read(p[0], 16384))
            self.buffer = p[0]
            actual = b, bytes(self.u.mem_read(c, d))
            i = len(self.requests)
            assert actual == PLAN[i]
            self.requests.append(actual)
            payload = self.data[i]
            self.u.mem_write(p[0], payload)
            self.put(p[2], 16385 if self.case == "size" and i == 2 else len(payload))
            return -3 if self.case == "timeout" and i == 2 else 0
        return super().dispatch(name, a, b, c, d, p)


class StockRoles(StockPhone, RolePhone):
    variant = "Roles"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == 73:
            return RolePhone.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        expected, body = PLAN[len(self.frames)]
        assert (sid, msg) == (1, expected)
        return body

    def respond(self, sid, msg, request):
        return self.data[len(self.frames) - 1]


class RoleTests(unittest.TestCase):
    def check(self, t, rc=0, opened=True):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertFalse(t.initialized)
        self.assertEqual(t.settings, [])
        self.assertEqual(t.requests, PLAN if opened else [])
        self.assertEqual(t.released, [1] if opened else [])
        self.assertLessEqual(len(t.queries), 1)
        self.assertLessEqual(len(t.direct), 1)
        t.clean()
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 29)
        combined = (t.msg + log + "".join(t.debug)).lower()
        for token in (
            "private",
            "91919",
            "sunsurf",
            "miworld",
            "shmms",
            "e-ideas",
            "xcap",
            "ims.test",
            "9476c91d",
        ):
            self.assertNotIn(token, combined)
        return t.msg

    def test_screen(self):
        t = RolePhone("multiple")
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 1.16   Exit 0",
                "Default slot  P1",
                "P1  OK  A1  v4",
                "P2  OK  A2  v4v6",
                "Default  OK  A1  v4",
                "Attach  OK  A1  v4",
                "P1 hint  SG data",
                "P2 hint  SG MMS",
                "Net C1  A1  ID data",
                "OTA 1   Release 0",
                "Same A = same APN",
            ],
        )
        self.assertTrue(t.export)
        self.assertEqual(t.direct, [NORMAL])
        self.check(RolePhone(app=False))

    @unittest.skipUnless(READY and DLL.is_file(), "Prepare RM-892 client, CM and WWAN")
    def test_stock(self):
        t = StockRoles("reply")
        t.data[1] = profile(b"iMs", 3)
        t.blob = client(server(provider(IMS, "ims")), 0)
        log = t.execute()
        self.assertEqual(t.exit, 0, t.msg)
        self.assertEqual([(s, m) for s, m, _ in t.frames], [(1, m) for m, _ in PLAN])
        self.assertEqual(t.opens, [1])
        self.assertEqual(t.released, [1])
        self.assertEqual(t.waits, [2000] * 5)
        self.assertIn("P2 hint  ims", t.msg)
        self.assertIn("Net C1  A2  ID IMS", t.msg)
        self.assertNotIn("PRIVATE", log + t.msg)

    def test_rm892_screen(self):
        # Only the equivalence classes are known. These strings are invented.
        t = RolePhone("multiple")
        t.data = [
            profile(b"PRIVATE-ONE", 0),
            profile(b"PRIVATE-TWO", 3),
            profile(b"private-one", 0),
            attach(b"private-one"),
            tlv(1, b"\1") + OK,
        ]
        t.blob = config("private-one")
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 1.16   Exit 0",
                "Default slot  P1",
                "P1  OK  A1  v4",
                "P2  OK  A2  v4v6",
                "Default  OK  A1  v4",
                "Attach  OK  A1  v4",
                "P1 hint  other",
                "P2 hint  other",
                "Net C1  A1  ID data",
                "OTA 1   Release 0",
                "Same A = same APN",
            ],
        )

    def test_distinct(self):
        t = RolePhone()
        t.data = [
            profile(b"e-ideas", 0),
            profile(b"IMS.TEST", 3),
            profile(b"xcap", 2),
            attach(b"PRIVATE", 2),
            tlv(1, b"\2") + OK,
        ]
        t.blob = config("miworld", UT)
        msg = self.check(t)
        for line in [
            "Default slot  P2",
            "P1 hint  shared",
            "P2 hint  ims.*",
            "Default  OK  A3  v6",
            "Attach  OK  A4  v4v6",
            "Net C1  A5  ID Ut",
        ]:
            self.assertIn(line, msg)
        t = RolePhone()
        t.data[0] = profile(b"mms.test", 1)
        t.data[1] = profile(b"XCAP", 3)
        t.data[3] = attach(b"xcap", 1)
        t.blob = config("xcap", uuid.UUID(int=1))
        msg = self.check(t)
        for line in [
            "P1  OK  A1  PPP",
            "P1 hint  mms",
            "P2 hint  SG Ut",
            "Attach  OK  A2  v6",
            "Net C1  A2  ID other",
        ]:
            self.assertIn(line, msg)

    def test_missing(self):
        t = RolePhone()
        t.data = [OK, profile(b"", 0), OK, attach(b""), FAIL]
        t.blob = config("", uuid.UUID(int=0))
        msg = self.check(t, 1)
        for line in [
            "Default slot  Q81 X5",
            "P1  OK  ?  ?",
            "P2  OK  empty  v4",
            "Net C1  empty  ID none",
        ]:
            self.assertIn(line, msg)

    def test_independent(self):
        for case, line, rc in [
            ("size", "Default  bad", 1),
            ("timeout", "Default  T-3", 1),
            ("release-failed", "Release -1", 1),
            ("no-open", "open -2", 13),
            ("denied", "load 5", 10),
            ("missing", "export", 11),
        ]:
            with self.subTest(case=case):
                t = RolePhone(case)
                msg = self.check(t, rc, rc == 1)
                self.assertIn(line, msg)
                self.assertIn("Net C1  A1  ID data", msg)

    def test_skip_config(self):
        for case, line in [
            ("reject-own", "Own D13003"),
            ("different", "Own C2"),
            ("close", "Close X13002"),
            ("no-config", "Net E127"),
            ("detail", "Net D13029"),
            ("wireless", "Net W1"),
            ("init", "Net init failed"),
        ]:
            with self.subTest(case=case):
                t = RolePhone(case)
                msg = self.check(t, 1)
                self.assertIn(line, msg)
                self.assertIn("Attach  OK  A1  v4", msg)
                self.assertIsNone(t.address)

    def test_layout(self):
        for case, line, offset in [
            ("denied-config", "D5", None),
            ("truncated", "V13", None),
            ("bad", "V13", 0),
            ("bad", "V13", 0x154),
            ("bad", "V13", 0x158),
        ]:
            t = RolePhone(case)
            if offset is not None:
                t.blob = t.blob[:offset] + word(1) + t.blob[offset + 4 :]
            self.assertIn("Net C1 Config " + line, self.check(t, 1))
        for invalid in ["\u0100", "x" * 63, "x" * 64, "x\ny"]:
            t = RolePhone()
            t.blob = config(invalid)
            self.assertIn("Net C1  invalid  ID data", self.check(t, 1))

    def test_malformed(self):
        for bad in [
            OK + OK,
            OK + b"\x14",
            OK + tlv(20, b"x") * 2,
            profile(b"PRIVATE", 4),
            profile(bytes(151), 0),
            profile(b"PRIVATE", 0) + b"\0",
        ]:
            t = RolePhone()
            t.data[0] = bad
            self.assertIn("P1  bad", self.check(t, 1))
            self.assertIn("P2  OK  A1", t.msg)
        t = RolePhone()
        t.data = [
            profile(b"PRIVATE\0", 0),
            profile(b"PRIVATE ", 3),
            FAIL,
            attach(b"sunsurf", 3),
            OK,
        ]
        msg = self.check(t, 1)
        for line in [
            "P1  OK  invalid",
            "P2  OK  invalid",
            "Default  Q81 X5",
            "Attach  bad",
            "Default slot  bad",
            "Net C1  A1  ID data",
        ]:
            self.assertIn(line, msg)
