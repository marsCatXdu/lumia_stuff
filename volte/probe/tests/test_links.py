"""0.21 ARM app with synthetic IP Helper and WDS responses only."""

import struct
import unittest

from test_arm import Phone, tlv, word
from test_connection import encode
from test_idl import MBB
from test_status import OK, error
from test_stock import DLL, StockPhone
from test_watch import Watch

LIB = 0x5030
IT, RT = 0x710000, 0x714000
IPDLL = r"C:\Windows\System32\IPHLPAPI.DLL"
INSTANCES = [21, 18, 16, 20, 19, 17]
SELECT = tlv(16, word(0x18001))
FRAME = {0x22: b"", 0x2D: SELECT}
ACTIVE = OK + tlv(31, b"\0\1") + tlv(43, b"\4") + tlv(44, b"\0") + tlv(20, b"PRIVATE")
UP = tlv(1, b"\2") + OK
DOWN = OK + tlv(1, b"\1")


def endpoint(i, kind=1):
    return bytes([kind, 1, i, 0]) + word(i + 200) + bytes(12)


class Links(Watch):
    variant = "Links"

    record = staticmethod(endpoint)

    def __init__(self, case="normal", app=True):
        assert app
        super().__init__(case)
        self.u.mem_map(IT, 0x8000)
        self.tables = []
        self.loaded = []
        self.ids = [self.record(i) for i in INSTANCES]
        self.replies = {
            i: [UP, ACTIVE] if i == 17 else [DOWN, error(15)] for i in range(16, 20)
        }
        self.wire = []
        self.raw = None
        self.active = None
        self.freed = []
        self.make_tables()

    def make_tables(self):
        # Unsorted synthetic interfaces. Neither Wi-Fi, down, cross-LUID,
        # loopback, expired nor non-default routes count as cellular defaults.
        self.put(IT, 5)
        for i, (index, t, status) in enumerate(
            [(31, 71, 1), (42, 244, 2), (55, 243, 1), (57, 244, 2), (61, 244, 7)]
        ):
            p = IT + 8 + 1352 * i
            self.put(p, index * 10)
            self.put(p + 8, index)
            self.put(p + 1128, t)
            self.put(p + 1156, status)
            self.u.mem_write(p + 30, b"PRIVATE")
        routes = [
            (31, 2),
            (42, 2),
            (55, 2),
            (55, 2),
            (55, 23),
            (55, 23),
            (55, 23),
            (55, 23),
        ]
        self.put(RT, len(routes))
        for i, (index, family) in enumerate(routes):
            p = RT + 8 + 104 * i
            self.put(p, index * 10 + (i == 4))
            self.put(p + 8, index)
            self.put(p + 12, family)
            self.put(p + 40, 64 if i == 5 else 0)
            self.put(p + 76, 0 if i == 6 else 300)
            self.put(p + 92, int(i == 7))

    def answer(self, i, msg, req):
        assert self.active == i and i in range(16, 20)
        assert req == FRAME[msg]
        self.wire.append((i, msg))
        return self.replies[i][int(msg == 0x2D)]

    def clean(self):
        if self.raw:
            assert not any(self.u.mem_read(self.raw, 16384))

    def dispatch(self, name, a, b, c, d, p):
        assert not name.startswith("Reg") and name not in (
            "DeviceIoControl",
            "ReadFile",
        )
        if name == "LoadLibraryExW":
            self.loaded.append(self.string(a))
            if self.string(a) == IPDLL:
                assert not b and not c
                return 0 if self.case == "no-ip" else LIB
        if name == "GetProcAddress" and a == LIB:
            fn = self.string(b, False)
            assert fn in ("GetIfTable2", "GetIpForwardTable2", "FreeMibTable")
            if self.case == "no-routes" and fn == "GetIpForwardTable2":
                return 0
            return self.trap(fn)
        if name == "GetIfTable2":
            if self.case == "access":
                return 5
            self.put(a, IT)
            self.tables.append(IT)
            return 0
        if name == "GetIpForwardTable2":
            assert not a
            if self.case == "route-error":
                return 5
            self.put(b, RT)
            self.tables.append(RT)
            return 0
        if name == "FreeMibTable":
            assert a in self.tables and a not in self.freed
            self.freed.append(a)
            return 0
        if name == "qmi_client_get_service_list":
            assert self.get(a + 8) == 1 and self.get(c) == 8
            self.seen.append(1)
            self.put(c, len(self.ids))
            self.put(d, len(self.ids) + int(self.case == "truncated"))
            if self.ids:
                self.u.mem_write(b, b"".join(self.ids))
            return -2 if self.case == "list-error" else 0
        if name == "qmi_client_init":
            assert not c and not d and not p[0] and self.active is None
            i = self.u.mem_read(a + 2, 1)[0]
            assert bytes(self.u.mem_read(a, 20)) == self.record(i)
            if self.case == "open-error" and i == 16:
                return -4
            self.active = i
            self.opens.append(i)
            self.put(p[1], 1000 + i)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            self.clean()
            assert c and p[1] == 16384 and p[3] == 1500
            self.raw = p[0]
            self.clean()
            blob = self.answer(a - 1000, b, bytes(self.u.mem_read(c, d)))
            self.u.mem_write(p[0], blob)
            self.put(p[2], 16385 if self.case == "oversize" else len(blob))
            return -3 if self.case == "timeout" else 0
        if name == "qmi_client_release":
            self.clean()
            assert self.active == a - 1000
            self.released.append(self.active)
            self.active = None
            return -1 if self.case == "release-error" else 0
        return Phone.dispatch(self, name, a, b, c, d, p)


class StockLinks(StockPhone, Links):
    variant = "Links"

    def __init__(self, mode):
        super().__init__(mode)
        # Historical synthetic 0.21 layout. Putting every QMUX instance
        # on slot 1 hid the selection bug. See test_transport for stock lookup.
        self.put(self.base + 0xA580, 2)
        self.put(self.base + 0xA58C, 0x7001F800)
        self.put(self.base + 0xA590, 0xBCDE)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == LIB:
            return Links.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def transport(self, name, a, b, c, d, p):
        if name == "lookup":
            if a == 0xABCD:
                if p[0]:
                    self.put(p[0], 0)
                return 0
            assert a == 0xBCDE and c == 1 and d == 1
            if p[0]:
                assert self.get(p[0]) >= len(self.ids)
                self.put(p[0], len(self.ids))
                self.u.mem_write(p[1], b"".join(self.ids))
            return len(self.ids)
        if name == "open":
            assert a == 0xBCDE and self.active is None
            i = self.get(p[0]) - 200
            assert i in range(16, 20)
            self.active = i
            self.client = b
            self.opens.append(i)
            return 1001
        if name == "send":
            assert self.get(b) == self.active + 200
            b = 0x7001F8E0
            self.put(b, 1)
        if name == "close":
            self.released.append(self.active)
            self.active = None
            return 0
        return super().transport(name, a, b, c, d, p)

    def expected(self, sid, msg):
        assert sid == 1
        return FRAME[msg]

    def respond(self, sid, msg, request):
        return self.answer(self.active, msg, request)


class LinkTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("four modem", t.dialogs[0])
        self.assertCountEqual(t.tables, t.freed)
        self.assertEqual(t.opens, t.released)
        self.assertIsNone(t.active)
        t.clean()
        self.assertNotIn("PRIVATE", t.msg + log + "".join(t.debug))
        s = t.dialogs[1]
        self.assertLessEqual(len(s.splitlines()), 11)
        self.assertLessEqual(max(map(len, s.splitlines())), 30)
        return s

    def test_four(self):
        t = Links()
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "Cell up/all 1/4",
                "Default v4/v6 1/0",
                "QMUX 4  WDS 6",
                "16 L1  Q15",
                "17 L2  OK P1 F4 I0",
                "18 L1  Q15",
                "19 L1  Q15",
                "L2 up  P slot  F IP  I IM",
                "Rel OK  Exit 0",
            ],
        )
        self.assertEqual(t.wire, [(i, m) for i in range(16, 20) for m in (0x22, 0x2D)])
        self.assertEqual(t.released, [16, 17, 18, 19])

    def test_cancel(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = Links(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(hasattr(t, "worker"))
            self.assertFalse(t.loaded or t.tables or t.seen or t.opens)

    def test_windows(self):
        for case, pattern in [
            ("access", "Cell up/all E5"),
            ("no-ip", "Cell up/all E126"),
            ("route-error", "Default v4/v6 E5"),
            ("no-routes", "Default v4/v6 E127"),
        ]:
            t = Links(case)
            self.assertIn(pattern, self.check(t, 1))
            self.assertEqual(len(t.wire), 8)
        t = Links()
        t.put(RT + 8 + 4 * 104, 550)
        self.assertIn("Default v4/v6 1/1", self.check(t))
        for address in (IT, RT):
            t = Links()
            t.put(address, 0xFFFFFFFF)
            self.assertIn("E13", self.check(t, 1))

    def test_selection(self):
        t = Links()
        t.ids = [
            endpoint(17, 0),
            endpoint(16),
            endpoint(16),
            endpoint(18),
            endpoint(20),
        ]
        s = self.check(t, 1)
        self.assertIn("16 duplicate", s)
        self.assertIn("17 absent", s)
        self.assertEqual(t.opens, [18])
        for case, code in [
            ("list-error", 12),
            ("truncated", 12),
            ("export", 11),
            ("denied", 10),
        ]:
            t = Links(case)
            self.check(t, code)
            self.assertFalse(t.opens)

    def test_stop(self):
        for case, text in [
            ("oversize", "16 bad"),
            ("timeout", "16 T-3"),
            ("release-error", "Rel 16 err -1"),
        ]:
            t = Links(case)
            self.assertIn(text, self.check(t, 1))
            self.assertEqual(t.released, [16])
            self.assertEqual(len(t.wire), 2 if case == "release-error" else 1)
        t = Links("open-error")
        self.assertIn("16 Open -4", self.check(t, 1))
        self.assertEqual(t.opens, [17, 18, 19])

    def test_bad(self):
        for reply in (
            [OK, ACTIVE],
            [UP, ACTIVE + tlv(31, b"\0\1")],
            [UP, OK + tlv(44, b"\2")],
            [DOWN, OK + b"\1"],
        ):
            t = Links()
            t.replies[16] = reply
            s = self.check(t, 1)
            self.assertIn("bad", s)
            self.assertNotIn("P1", s)
            self.assertEqual(t.opens, [16])

    def test_unknown(self):
        t = Links()
        t.replies[16] = [error(3), OK]
        t.replies[18] = [UP, OK + tlv(31, b"\1\2") + tlv(43, b"\6") + tlv(44, b"\1")]
        t.replies[19] = [UP, error(3) + tlv(31, b"\0\5")]
        s = self.check(t)
        self.assertIn("16 Q3  OK P? F? I?", s)
        self.assertIn("18 L2  OK P? F6 I1", s)
        self.assertIn("19 L2  Q3", s)
        self.assertNotIn("P5", s)

    @unittest.skipUnless(DLL.is_file() and MBB.is_file(), "Prepare 925 SG MBB and QCCI")
    def test_stock(self):
        self.assertEqual(encode(0x2D, struct.pack("<II", 1, 0x18001)), SELECT)
        t = StockLinks("reply")
        self.assertIn("17 L2  OK P1 F4 I0", self.check(t))
        self.assertEqual(t.waits, [1500] * 8)
        self.assertEqual(t.wire, [(i, m) for i in range(16, 20) for m in (0x22, 0x2D)])
