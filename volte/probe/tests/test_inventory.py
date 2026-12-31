"""Exercise 0.12 with a typed Windows directory and synthetic WDS slots."""

import struct
import unittest
import uuid

from test_arm import tlv, word
from test_cellular import READY_ENUM, TYPES, wrapper
from test_config import READY, client, provider, server, wide
from test_mapping import ALT_IDS, IMS, INTERNET, UT
from test_profiles import FAIL, OK
from test_roles import CONFIG, PLAN, RolePhone, config, profile
from test_stock import DLL, StockPhone

ENUM = "CmEnumConnectionsConfigByType"
SYMS = ["CmApiInit", "CmApiDeinit", ENUM, CONFIG]
NONE = uuid.UUID(int=0)
NET_NAME = "PRIVATE_i10@WAP"
V_NAME = "PRIVATE_v10@WAP"
M_NAME = "PRIVATE_m10@WAP"


def entry(kind, apn, guid=INTERNET):
    raw = bytearray(config(apn, guid))
    raw[0x104:0x114] = kind
    return bytes(raw)


def directory(names):
    return (
        word(4)
        + word(len(names))
        + b"".join(wide(s)[:130].ljust(130, b"\0") for s in names)
    )


class Phone12(RolePhone):
    variant = "Inventory"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.data = [
            profile(b"PRIVATE-ONE", 0),
            profile(b"PRIVATE-TWO", 3) + tlv(0x10, b"PRIVATE-LABEL"),
        ]
        self.rows = [
            {NET_NAME: entry(TYPES[0], "private-one")},
            {M_NAME: entry(TYPES[1], "private-two", NONE)},
            {},
            {},
        ]
        self.responses = {}
        self.lookups = []
        self.types = []
        self.list_buf = None
        self.allowed = []
        self.real = False

    def list_reply(self, kind, size):
        index = TYPES.index(kind)
        if self.real:
            rows = [
                (TYPES[i], label, 1)
                for i, group in enumerate(self.rows)
                for label in group
            ]
            return wrapper(kind, rows, size)
        return self.responses.get(index, (0, size, directory(self.rows[index])))

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == 73:
            fn = self.string(b, False)
            assert fn == SYMS[len(self.symbols)]
            self.symbols.append(fn)
            if fn == ENUM and self.case == "no-list":
                self.last = 127
                return 0
            return self.trap(fn)
        if name == "CmApiInit":
            assert self.symbols == SYMS and not self.initialized
            self.initialized = self.case != "init"
            return int(self.initialized)
        if name == ENUM:
            assert self.initialized
            kind = struct.pack("<4I", a, b, c, d)
            assert kind == TYPES[len(self.types)]
            self.types.append(kind)
            buf, sizep = p[:2]
            size = self.get(sizep)
            assert size == 4172 and self.u.mem_read(buf, size) == word(4) + bytes(
                size - 4
            )
            self.list_buf = buf
            rc, n, blob = self.list_reply(kind, size)
            assert len(blob) <= size
            self.u.mem_write(buf, blob)
            self.put(sizep, n)
            self.allowed = list(self.rows[len(self.types) - 1]) if not rc else []
            return rc
        if name == CONFIG:
            assert self.initialized and self.get(c) == 0x418
            assert self.u.mem_read(b, 0x418) == word(4) + bytes(0x414)
            self.address = b
            label = self.string(a)
            assert self.allowed and self.allowed.pop(0) == label
            self.lookups.append(label)
            blob = self.rows[len(self.types) - 1][label]
            self.u.mem_write(b, blob)
            if self.case == "short" and label == M_NAME:
                self.put(c, 0x417)
            return 5 if self.case == "deny" and label == M_NAME else 0
        if name == "CmApiDeinit":
            assert self.initialized and self.types == TYPES
            assert not any(self.u.mem_read(self.list_buf, 4172))
            if self.address:
                assert not any(self.u.mem_read(self.address, 0x418))
            self.initialized = False
            return 0
        return super().dispatch(name, a, b, c, d, p)


class Stock12(StockPhone, Phone12):
    variant = "Inventory"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == 73:
            return Phone12.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        expected, body = PLAN[:2][len(self.frames)]
        assert (sid, msg) == (1, expected)
        return body

    def respond(self, sid, msg, request):
        return self.data[len(self.frames) - 1]


class InventoryTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertFalse(t.initialized)
        self.assertFalse(t.settings or t.queries or t.direct)
        self.assertLessEqual(len(t.lookups), 32)
        if not t.real:
            self.assertEqual(t.requests, [] if rc in (10, 11, 12, 13) else PLAN[:2])
            t.clean()
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        for marker in (
            "private",
            "@wap",
            "ims-olp",
            "a05dc613",
            "6f614da0",
            "mcnims",
            "sunsurf",
            "mms.test",
        ):
            self.assertNotIn(marker, (log + t.msg + "".join(t.debug)).lower())
        return t.msg

    def test_rm892_screen(self):
        t = Phone12("multiple")
        t.rows[1][M_NAME] = entry(TYPES[1], "PRIVATE-different", NONE)
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 1.16   Exit 0",
                "P1 OK  P2 OK  Diff 1",
                "P2 APN other  Name other",
                "CM 4/4  Read 2/2",
                "APN P1/P2 1/0  ? 0",
                "Data ID P1/all  1/1",
                "IMS ID P2/all  0/0",
                "Alt ID P2/all  0/0",
                "Tag v P2/all  0/0",
                "Tag m P2/all  0/1",
                "CM err 0  Release 0",
            ],
        )

    def test_screen(self):
        t = Phone12("multiple")
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "WDS 1.16   Exit 0",
                "P1 OK  P2 OK  Diff 1",
                "P2 APN other  Name other",
                "CM 4/4  Read 2/2",
                "APN P1/P2 1/1  ? 0",
                "Data ID P1/all  1/1",
                "IMS ID P2/all  0/0",
                "Alt ID P2/all  0/0",
                "Tag v P2/all  0/0",
                "Tag m P2/all  1/1",
                "CM err 0  Release 0",
            ],
        )
        self.check(Phone12(app=False))

    @unittest.skipUnless(
        READY and READY_ENUM and DLL.is_file(), "Prepare pinned RM-892 files"
    )
    def test_combined(self):
        t = Stock12("reply")
        t.real = True
        t.rows = [
            {NET_NAME: client(server(provider(INTERNET, "alpha"), TYPES[0]), 0)},
            {},
            {},
            {V_NAME: client(server(provider(IMS, "IMS-olp"), TYPES[3]), 0)},
        ]
        t.data = [profile(b"alpha", 0), profile(b"ims-olp", 3) + tlv(0x10, b"VoLTE")]
        msg = self.check(t)
        self.assertEqual(t.lookups, [NET_NAME, V_NAME])
        self.assertEqual([(s, m) for s, m, _ in t.frames], [(1, 43)] * 2)
        self.assertEqual(t.opens, [1])
        self.assertEqual(t.released, [1])
        self.assertEqual(t.waits, [2000] * 2)
        for line in [
            "P2 APN voice  Name voice",
            "IMS ID P2/all  1/1",
            "Tag v P2/all  1/1",
        ]:
            self.assertIn(line, msg)

    def test_mismatched(self):
        t = Phone12()
        t.rows[0][V_NAME] = entry(TYPES[0], "private-other", IMS)
        t.rows[1] = {
            f"PRIVATE_{i}": entry(TYPES[1], "PRIVATE-TWO", alt)
            for i, alt in enumerate(ALT_IDS)
        }
        t.rows[2] = {"PRIVATE_mX@WAP": entry(TYPES[2], "", UT)}
        t.rows[3] = {"PRIVATE_v@WAP": entry(TYPES[3], "PRIVATE-TWO", IMS)}
        msg = self.check(t)
        for line in [
            "Read 6/6",
            "APN P1/P2 1/3  ? 1",
            "IMS ID P2/all  1/2",
            "Tag v P2/all  1/2",
            "Alt ID P2/all  2/2",
            "Tag m P2/all  0/0",
        ]:
            self.assertIn(line, msg)

    def test_no_match_and_hints(self):
        for apn, label, hint in [
            (b"mms.test", b"Emergency", "mms  Name SOS"),
            (b"sos", b"IMS", "SOS  Name ims"),
            (b"mcnims", b"none", "voice  Name other"),
            (b"PRIVATE-ONE", b"internet", "other  Name data"),
        ]:
            t = Phone12()
            t.data[1] = profile(apn, 3) + tlv(0x10, label)
            msg = self.check(t)
            self.assertIn("P2 APN " + hint, msg)
            if apn == b"PRIVATE-ONE":
                self.assertIn("Diff 0", msg)
                self.assertIn("P1/P2 1/1", msg)
            else:
                self.assertIn("P1/P2 1/0", msg)

    def test_controls(self):
        t = Phone12()
        t.rows[0] = {}
        self.assertIn("Data ID P1/all  0/0", self.check(t, 1))
        t = Phone12()
        t.rows = [{}] * 4
        msg = self.check(t, 1)
        self.assertIn("Read 0/0", msg)
        self.assertIn("IMS ID P2/all  ?/?", msg)
        t = Phone12()
        t.rows[0][NET_NAME] = entry(TYPES[0], "private-one", NONE)
        self.assertIn("APN P1/P2 1/1", self.check(t, 1))

    def test_bad_list(self):
        valid = directory([M_NAME])
        for rc, size, raw, code in [
            (5, 4172, valid, "E5"),
            (13010, 5500, valid, "E13010"),
            (0, 4173, valid, "L13"),
            (0, 139, valid, "L13"),
            (0, 140, directory(["one", "two"]), "L13"),
            (0, 4172, word(3) + valid[4:], "L13"),
            (0, 4172, word(4) + word(33), "L13"),
            (0, 4172, directory([""]), "L13"),
            (0, 4172, directory(["x" * 65]), "L13"),
            (0, 4172, directory([M_NAME, M_NAME]), "L13"),
        ]:
            t = Phone12()
            t.responses[1] = (rc, size, raw)
            msg = self.check(t, 1)
            self.assertEqual(t.lookups, [NET_NAME])
            self.assertIn("CM 3/4  Read 1/1", msg)
            self.assertIn("CM err " + code, msg)

    def test_bounded(self):
        t = Phone12()
        t.rows[1] = {
            f"PRIVATE-{i}": entry(TYPES[1], "private-two", IMS) for i in range(32)
        }
        self.assertIn("CM err B234", self.check(t, 1))
        self.assertEqual(t.lookups, [NET_NAME])
        t = Phone12()
        t.rows[1] = {
            f"PRIVATE-{i}": entry(TYPES[1], "private-two", IMS) for i in range(31)
        }
        self.assertIn("IMS ID P2/all  31/31", self.check(t))
        self.assertEqual(len(t.lookups), 32)

    def test_bad_config(self):
        for case, code in [("short", "V13"), ("deny", "C5")]:
            t = Phone12(case)
            self.assertIn("CM err " + code, self.check(t, 1))
            self.assertIn("Read 1/2", t.msg)
        for offset in (0, 0x104, 0x154, 0x158):
            t = Phone12()
            raw = bytearray(t.rows[1][M_NAME])
            raw[offset] ^= 1
            t.rows[1][M_NAME] = bytes(raw)
            self.assertIn("CM err V13", self.check(t, 1))
            self.assertIn("Tag m P2/all  0/0", t.msg)
        t = Phone12()
        t.rows[1][M_NAME] = entry(TYPES[1], "x" * 63, IMS)
        self.assertIn("CM err A13", self.check(t, 1))
        self.assertIn("APN P1/P2 1/0  ? 1", t.msg)

    def test_partial(self):
        for case, rc, line in [
            ("load", 1, "CM err W5"),
            ("init", 1, "CM err I5"),
            ("no-list", 1, "CM err W127"),
            ("denied", 10, "P1/P2 ?/?"),
            ("missing", 11, "P1/P2 ?/?"),
            ("no-open", 13, "P1/P2 ?/?"),
            ("release-failed", 1, "Release -1"),
        ]:
            with self.subTest(case=case):
                self.assertIn(line, self.check(Phone12(case), rc))
        for raw in [
            FAIL,
            OK,
            profile(b"", 0),
            profile(b"PRIVATE", 3) + tlv(0x10, bytes(51)),
            profile(b"PRIVATE", 3) + tlv(0x10, b"IMS") + b"\x10",
        ]:
            t = Phone12()
            t.data[1] = raw
            msg = self.check(t, 1)
            self.assertIn("P1/P2 1/?", msg)
            self.assertIn("Tag m P2/all  ?/1", msg)
            self.assertIn("P2 APN ?  Name ?", msg)
