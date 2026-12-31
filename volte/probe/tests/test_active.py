"""Read-only 0.23 comparison under ARM emulation. No phone I/O."""

import struct
import unittest

import test_links as old
from test_arm import response, tlv, word
from test_directory import Q_PATH
from test_status import OK, error
from test_stock import DLL
from test_transport import Channels, Factory

SELECT = tlv(16, word(0x19C01))
SETTINGS = old.ACTIVE + tlv(0x22, b"\0") + tlv(0x23, b"\0") + tlv(0x24, b"\0")
MESSAGES = {1: (0x22, 0x2D), 18: (0x26, 0x37), 33: (0x20, 0x21), 5: (0x48,)}
CODES = {18: [3, 213], 33: [3, 3], 5: [52]}
VERSIONS = {1: (1, 23), 18: (1, 0), 33: (1, 0), 5: (1, 10)}


class Trial:
    variant = "Active"
    versions = VERSIONS

    def __init__(self, *args):
        super().__init__(*args)
        self.up = {19}
        self.after = None
        self.responses = {}
        self.calls = []
        self.round = 0

    def expected(self, sid, msg):
        assert msg in MESSAGES[sid]
        return SELECT if (sid, msg) == (1, 0x2D) else b""

    def respond(self, sid, msg, request):
        i = self.active
        assert 16 <= i <= 19 and sid == self.sid
        assert request == self.expected(sid, msg)
        if (sid, i, msg) == (1, 16, 0x22):
            self.round += 1
            if self.round == 2 and self.after is not None:
                self.up = self.after
        self.calls.append((sid, i, msg))
        key = (sid, i, msg)
        if (self.round, key) in self.responses:
            return self.responses[self.round, key]
        if key in self.responses:
            return self.responses[key]
        if sid == 1:
            if msg == 0x22:
                return old.UP if i in self.up else old.DOWN
            assert i in self.up
            return SETTINGS
        return error(CODES[sid][MESSAGES[sid].index(msg)])


class Original(Trial, Factory):
    """Follow allocation one step past the original 0.22 harness."""

    def allocate(self, u, pc, size, data):
        if pc == self.base + 0x5710:
            super().allocate(u, pc, size, data)
        else:
            # Let QCCI prepare its own service/link request at 0x58B4.
            assert pc == self.base + 0x58B4

    def dispatch(self, name, a, b, c, d, p):
        if name == "stock.DeviceIoControl" and b == 0x12410:
            # Simulated client ID returned to the emulated DLL only.
            assert a == 123 and d == 8 and p[1] == 1 and self.active is None
            self.sid, link = struct.unpack("<II", self.u.mem_read(c, d))
            assert self.sid in self.versions and 0 <= link < 4
            self.links.append(link)
            self.active = 16 + link
            self.opens.append(self.active)
            self.u.mem_write(p[0], b"\1")
            self.put(p[2], 1)
            return 1
        return super().dispatch(name, a, b, c, d, p)


class Sim(Trial, Channels):
    def __init__(self, case="normal"):
        super().__init__(case)
        self.lists = {
            sid: [self.endpoint(sid, i) for i in old.INSTANCES] for sid in VERSIONS
        }
        for sid in (18, 33):
            self.lists[sid].insert(0, old.endpoint(0, 0))

    def endpoint(self, sid, i):
        return self.record(i)[:4] + word(1000 * sid + i) + bytes(12)

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_get_service_list":
            assert self.active is None and self.get(c) == 8 and self.get(a + 4) == 1
            self.sid = sid = self.get(a + 8)
            entries = self.lists[sid]
            self.seen.append(sid)
            self.put(c, len(entries))
            self.put(d, len(entries) + int(self.case == "short" and sid == 33))
            if entries:
                self.u.mem_write(b, b"".join(entries))
            return 0
        if name == "qmi_client_init":
            assert self.get(b + 8) == self.sid and not (c or d or p[0])
            i = self.u.mem_read(a + 2, 1)[0]
            assert self.u.mem_read(a, 20) == self.endpoint(self.sid, i)
            assert self.active is None and i in range(16, 20)
            if self.case == "open" and (self.sid, i) == (18, 19):
                return -4
            self.active = i
            self.opens.append(i)
            self.put(p[1], 1000 + i)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            assert a == 1000 + self.active and c and p[1] == 16384
            assert p[3] == (1500 if self.sid == 1 else 1000)
            self.clean()
            self.raw = p[0]
            self.clean()
            data = self.respond(self.sid, b, bytes(self.u.mem_read(c, d)))
            self.u.mem_write(p[0], data)
            self.put(p[2], len(data))
            return -3 if self.case == "send" and self.sid == 33 else 0
        if name == "qmi_client_release" and self.case == "close" and self.sid == 18:
            assert not super().dispatch(name, a, b, c, d, p)
            return -1
        return super().dispatch(name, a, b, c, d, p)


class ActiveTests(unittest.TestCase):
    check = old.LinkTests.check

    def baseline(self, t):
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "16-19 1/1/1/2",
                "A 4.19  C 1.16",
                "A OK P1 F4 I0 PCO0",
                "Proxy 4/6/N 0/?/0",
                "A IMS Q3/Q213 Flag ?",
                "C IMS Q3/Q213 Flag ?",
                "A IMSA Q3/Q3",
                "C IMSA Q3/Q3",
                "A Reg ?/? Voice ?/?",
                "WMS A/C Q52/Q52",
                "End same Rel OK Exit 0",
            ],
        )
        wds = [(1, i, 0x22) for i in range(16, 20)] + [(1, 19, 0x2D)]
        paired = [
            (sid, i, m) for sid in (18, 33, 5) for i in (19, 16) for m in MESSAGES[sid]
        ]
        self.assertEqual(t.calls, wds + paired + wds)
        self.assertEqual(t.released, [16, 17, 18, 19] + [19, 16] * 3 + [16, 17, 18, 19])
        self.assertFalse(t.tables)

    def test_control(self):
        self.baseline(Sim())

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_factory(self):
        t = Original()
        self.baseline(t)
        self.assertEqual(t.links, [i - 16 for i in t.opens])
        self.assertEqual(t.waits, [1500] * 5 + [1000] * 10 + [1500] * 5)

    def test_move(self):
        for active in (16, 17, 18, 19):
            t = Sim()
            t.up = {active}
            control = 17 if active == 16 else 16
            s = self.check(t)
            self.assertIn(f"A {active - 15}.{active}  C {control - 15}.{control}", s)
            self.assertEqual(t.opens[4:10], [active, control] * 3)

    def test_positive(self):
        t = Sim()
        t.responses[1, 19, 0x2D] = (
            old.ACTIVE
            + tlv(0x22, b"\1")
            + tlv(0x23, b"\1ABCD")
            + tlv(0x24, b"\2\7\0PRIVATE\3\0two")
            + tlv(0x2E, b"\1PRIVATE-PROXY-IP")
        )
        t.responses[18, 19, 0x26] = OK + tlv(0x13, b"\0")
        for sid, msg in ((18, 0x37), (33, 0x20), (33, 0x21)):
            t.responses[sid, 19, msg] = response(sid, msg, b"")
        t.responses[5, 19, 0x48] = OK + tlv(16, b"\1")
        s = self.check(t)
        for text in (
            "A OK P1 F4 I0 PCO1",
            "Proxy 4/6/N 1/1/2",
            "A IMS OK/OK Flag 1",
            "A IMSA OK/OK",
            "C IMSA Q3/Q3",
            "A Reg 1/2 Voice 2/1",
            "WMS A/C R1/Q52",
        ):
            self.assertIn(text, s)
        self.assertNotIn("ABCD", s + t.log.decode())

    def test_absent_and_rejected(self):
        t = Sim()
        t.responses[1, 19, 0x2D] = old.ACTIVE
        t.responses[18, 19, 0x37] = error(213) + tlv(0x13, b"\1")
        t.responses[33, 19, 0x20] = error(3) + tlv(16, b"\1")
        t.responses[5, 19, 0x48] = OK
        s = self.check(t)
        for text in (
            "Proxy 4/6/N ?/?/?",
            "PCO?",
            "Flag ?",
            "A Reg ?/?",
            "WMS A/C R?/Q52",
        ):
            self.assertIn(text, s)
        t = Sim()
        t.responses[1, 19, 0x2D] = error(15) + tlv(0x23, b"\0")
        s = self.check(t, 1)
        self.assertIn("A Q15 P? F? I? PCO?", s)
        self.assertIn("Proxy 4/6/N ?/?/?", s)
        self.assertIn("End ?", s)

    def test_changes(self):
        for after in (set(), {16, 19}, {18}):
            t = Sim()
            t.after = after
            self.assertIn("End diff", self.check(t, 1))
        for change in (
            SETTINGS.replace(tlv(31, b"\0\1"), tlv(31, b"\0\2")),
            old.ACTIVE,
        ):
            t = Sim()
            t.responses[2, (1, 19, 0x2D)] = change
            self.assertIn("End diff", self.check(t, 1))
        t = Sim()
        t.responses[2, (1, 19, 0x22)] = error(3)
        self.assertIn("End ?", self.check(t, 1))

    def test_no_pair(self):
        for up in (set(), {18, 19}, {16, 17, 18, 19}):
            t = Sim()
            t.up = up
            self.assertIn("No comparison", self.check(t, 1))
            self.assertEqual(t.seen, [1])
        for state in (error(3), OK + tlv(1, b"\3"), OK + tlv(1, b"\4")):
            t = Sim()
            t.responses[1, 17, 0x22] = state
            self.assertIn("No comparison", self.check(t, 1))
            self.assertEqual(t.seen, [1])

    def test_service_lookup(self):
        for case, text in (
            ("short", "A IMSA E-100"),
            ("open", "A IMS E-4"),
            ("duplicate", "A IMSA E-101"),
            ("missing", "A IMSA E-102"),
            ("conflict", "A IMSA E-101"),
        ):
            t = Sim(case)
            if case == "duplicate":
                t.lists[33].append(t.endpoint(33, 19))
            if case == "missing":
                t.lists[33].remove(t.endpoint(33, 19))
            if case == "conflict":
                t.lists[33].append(old.endpoint(21, 4))
            s = self.check(t, 1)
            self.assertIn(text, s)
            self.assertIn("End same", s)
            self.assertIn("WMS A/C Q52/Q52", s)
        t = Sim()
        t.lists[1].append(old.endpoint(21, 4))
        self.assertIn("No comparison", self.check(t, 1))
        self.assertFalse(t.opens)

    def test_replies(self):
        for tag, value in (
            (0x23, b""),
            (0x23, b"\1abc"),
            (0x23, b"\x15" + bytes(84)),
            (0x22, b"\2"),
            (0x24, b"\1\1"),
            (0x24, b"\0A"),
            (0x24, b"\1\3\0ab"),
            (0x24, b"\x10" + bytes(32)),
            (0x24, b"\1\1\1" + bytes(257)),
            (0x2E, b"\1bad"),
            (0x2B, b"\4"),
        ):
            t = Sim()
            t.responses[1, 19, 0x2D] = old.ACTIVE + tlv(tag, value)
            self.assertIn("19 bad P? F?", self.check(t, 1))
            self.assertEqual(t.seen, [1])
        for case, text in (
            ("send", "A IMSA T-3/-"),
            ("close", "Rel err"),
            ("bad", "C IMS bad/-"),
        ):
            t = Sim(case)
            if case == "bad":
                t.responses[18, 16, 0x26] = OK + tlv(0x13, b"\2")
            self.assertIn(text, self.check(t, 1))
            self.assertNotIn(5, t.seen)
            self.assertEqual(t.round, 1)

    def test_opt_in(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.loaded or t.tables or t.seen or t.opens)
        for case, rc in (("denied", 10), ("export", 11)):
            t = Sim(case)
            self.check(t, rc)
            self.assertFalse(t.opens)
