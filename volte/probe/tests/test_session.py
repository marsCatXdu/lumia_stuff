"""Execute the 0.24 foreground app with a stateful, isolated modem double.

Never open any real device. Even the optional factory path has intercepted
device access and synthesizes allocation, transfer and close in emulator RAM.
"""

import struct
import unittest

from test_arm import tlv, word
from test_directory import Q_PATH
from test_links import ACTIVE, DOWN, IT, RT, UP
from test_status import OK, error
from test_stock import DLL, StockPhone
from test_transport import Channels, Factory
from unicorn.arm_const import UC_ARM_REG_SP as SP_REG

LABEL = b"LQ24-123abcde"
HANDLE = bytes.fromhex("bcadf013")
PROFILE = (
    tlv(16, LABEL) + tlv(17, b"\3") + tlv(20, b"ims") + tlv(31, b"\1") + tlv(34, b"\1")
)
CREATE = tlv(1, b"\0") + PROFILE + tlv(143, b"\0")
V6 = tlv(1, b"\6")
GET = tlv(16, word(0x18001))
BASE = tlv(16, word(0x19C01))
RUNTIME = tlv(16, word(0x19D09))
STOP = tlv(1, HANDLE)
HOME = OK + tlv(1, bytes((1, 1, 1, 2, 1, 8))) + tlv(16, b"\1") + tlv(0x12, b"PRIVATE")
QUIET = OK + tlv(16, b"\0") + tlv(19, b"PRIVATE")
ERROR = error(14) + tlv(16, b"\2\0") + tlv(17, struct.pack("<Hh", 6, 27))
VERSIONS = {1: (1, 23), 3: (1, 25), 9: (2, 1)}


def slot(i):
    return tlv(1, bytes([0, i]))


def start(i):
    return tlv(20, b"ims") + tlv(25, b"\6") + tlv(49, bytes([i]))


def profile_list(ids):
    return OK + tlv(
        1, bytes([len(ids)]) + b"".join(bytes([0, i, 7]) + b"PRIVATE" for i in ids)
    )


def live(i):
    return (
        OK
        + tlv(20, b"ims")
        + tlv(31, bytes([0, i]))
        + tlv(34, b"\1")
        + tlv(35, b"\0")
        + tlv(36, b"\0")
        + tlv(37, b"PRIVATE-ADDRESS!" + b"\x40")
        + tlv(43, b"\6")
        + tlv(44, b"\1")
        + tlv(46, b"\1PRIVATE-PROXY-IP")
    )


class Scenario:
    variant = "Trial"
    budget = 16_000_000
    versions = VERSIONS
    runtime = staticmethod(live)

    def __init__(self, *args):
        self.live_clients = {}
        self.trace = []
        self.opened = []
        self.closed = []
        self.issued = None
        self.temp = False
        self.connected = False
        self.removed = False
        self.slot = 6
        self.nroute = 0
        self.settings = 0
        self.controls = 0
        self.scenario = {}
        self.counts = {}
        self.target = None
        super().__init__(*args)

    def new_client(self, h, sid, i):
        assert h not in self.live_clients and sid in self.versions and 16 <= i <= 19
        self.live_clients[h] = sid, i
        self.opened.append((h, sid, i))

    def drop_client(self, h):
        sid, i = self.live_clients.pop(h)
        self.closed.append((h, sid, i))
        return -1 if self.case == "bad-release" and h == self.target else 0

    def payload(self, h, sid, i, msg):
        assert (sid, i) == self.live_clients[h]
        if sid == 3:
            assert i == 16 and msg == 0x24
            return b""
        if sid == 9:
            assert i == 16 and msg == 0x2F
            return b""
        assert sid == 1
        if msg == 0x22:
            return b""
        if msg == 0x2D:
            return RUNTIME if h == self.target else BASE
        assert i == 16
        if msg == 0x4D:
            assert self.target is None
            self.target = h
        assert self.target == h
        return {
            0x4D: V6,
            0x2A: tlv(16, b"\0"),
            0x27: CREATE,
            0x2B: slot(self.slot),
            0x20: start(self.slot),
            0x21: STOP,
            0x29: slot(self.slot),
        }[msg]

    def answer(self, h, sid, i, msg):
        key = (sid, i, msg)
        n = self.counts.get(key, 0) + 1
        self.counts[key] = n
        self.trace.append((h, sid, i, msg))
        if sid == 1 and msg == 0x2B:
            assert self.temp
            self.settings += 1
        if (*key, n) in self.scenario:
            return self.scenario[*key, n]
        if key in self.scenario:
            return self.scenario[key]
        if sid == 3:
            return HOME
        if sid == 9:
            return QUIET
        if msg == 0x22:
            if i == 19:
                return UP
            return UP if self.connected and h == self.target else DOWN
        if msg == 0x2D:
            if h == self.target:
                assert self.connected
                return self.runtime(self.slot)
            # An injected second up channel also gets a runtime query.
            return ACTIVE if i == 19 else error(15)
        if msg == 0x4D:
            return OK
        if msg == 0x2A:
            ids = [4, 1, 5, 2, 3] + ([self.slot] if self.temp else [])
            return profile_list(ids)
        if msg == 0x27:
            assert not self.temp and not self.removed
            self.temp = True
            return OK + slot(self.slot)
        if msg == 0x2B:
            return OK + PROFILE
        if msg == 0x20:
            assert self.temp and self.settings >= 2 and self.issued is None
            self.issued = h
            self.connected = True
            return OK + STOP
        if msg == 0x21:
            assert self.connected and self.issued == h
            self.connected = False
            return OK
        if msg == 0x29:
            assert self.temp and not self.connected and self.settings >= 2
            self.temp = False
            self.removed = True
            return OK
        raise AssertionError(msg)

    def dispatch(self, name, a, b, c, d, p):
        if name == "FreeMibTable":
            assert self.tables.count(a) > self.freed.count(a)
            self.freed.append(a)
            return 0
        if name == "GetIpForwardTable2":
            self.nroute += 1
            if self.case == "route-change" and self.nroute == 3:
                # Keep the same total but move the valid default to a new LUID.
                self.put(IT + 8 + 1352 * 2, 900)
                for j in (2, 3):
                    self.put(RT + 8 + 104 * j, 900)
        if name == "Sleep":
            assert a in (33, 300)
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def actions(self):
        return [
            m
            for _, sid, _, m in self.trace
            if sid == 1 and m in (0x27, 0x20, 0x21, 0x29)
        ]


class Sim(Scenario, Channels):
    def record_for(self, sid, i):
        return (
            bytes([i - 15, self.versions[sid][0], i, 0])
            + word(1000 * sid + i)
            + bytes(12)
        )

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_get_service_list":
            sid = self.get(a + 8)
            assert self.get(a + 4) == self.versions[sid][0] and self.get(c) == 8
            ids = [self.record_for(sid, i) for i in (20, 17, 21, 16, 19, 18)]
            if self.case == "duplicate" and sid == 1:
                ids.append(self.record_for(sid, 16))
            self.u.mem_write(b, b"".join(ids))
            self.put(c, len(ids))
            self.put(d, len(ids) + int(self.case == "short"))
            self.seen.append(sid)
            return 0
        if name == "qmi_client_init":
            sid = self.get(b + 8)
            i = self.u.mem_read(a + 2, 1)[0]
            assert self.u.mem_read(a, 20) == self.record_for(sid, i)
            assert not c and not d and not p[0]
            if self.case == "open-error" and i == 19 and self.connected:
                return -4
            h = 1000 + len(self.opened)
            self.new_client(h, sid, i)
            self.put(p[1], h)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            sid, i = self.live_clients[a]
            self.clean()
            self.raw = p[0]
            self.clean()
            assert p[1] == 16384
            raw = bytes(self.u.mem_read(c, d))
            assert raw == self.payload(a, sid, i, b), (sid, i, b, raw)
            out = self.answer(a, sid, i, b)
            if out is None:
                return -3
            self.u.mem_write(p[0], out)
            self.put(p[2], len(out))
            return 0
        if name == "qmi_client_release":
            self.clean()
            return self.drop_client(a)
        return super().dispatch(name, a, b, c, d, p)


class Original(Scenario, Factory):
    frame_sizes = (7, 11, 12, 14, 7 + len(CREATE), 7 + len(start(6)))

    def allocate(self, u, pc, size, data):
        if pc == self.base + 0x5710:
            super().allocate(u, pc, size, data)
        else:
            assert pc == self.base + 0x58B4

    def dispatch(self, name, a, b, c, d, p):
        if name == "stock.DeviceIoControl" and b == 0x12410:
            assert a == 123 and d == 8 and p[1] == 1
            sid, link = struct.unpack("<II", self.u.mem_read(c, d))
            self.new_client(self.get(self.u.reg_read(SP_REG) + 0x60), sid, 16 + link)
            self.u.mem_write(p[0], b"\1")
            self.put(p[2], 1)
            return 1
        return super().dispatch(name, a, b, c, d, p)

    def transport(self, name, a, b, c, d, p):
        sid, i = self.live_clients[a]
        assert self.get(a + 16) == i and self.get(a + 12) == sid
        if name == "close":
            return self.drop_client(a)
        assert name == "send"
        self.current = a
        self.client = self.get(a)
        b = 0x7001F8E0
        self.put(b, sid)
        msg = struct.unpack("<H", self.u.mem_read(c + 3, 2))[0]
        if self.case == "lost-start" and sid == 1 and msg == 0x20:
            # The modem went up but its reply never reached QCCI.
            self.answer(a, sid, i, msg)
            self.mode = "timeout"
        else:
            self.mode = "reply"
        return StockPhone.transport(self, name, 1000 + sid, b, c, d, p)

    def expected(self, sid, msg):
        return self.payload(self.current, sid, self.live_clients[self.current][1], msg)

    def respond(self, sid, msg, request):
        return self.answer(self.current, sid, self.live_clients[self.current][1], msg)


# Reconstruct only the fields shown on the handset, with a synthetic frame.
UNKNOWN_CAUSE = error(14) + tlv(16, b"\1\0") + tlv(17, struct.pack("<Hh", 2, 204))


class SessionTests(unittest.TestCase):
    sim = Sim
    factory = Original
    label = LABEL
    heading = "IMS v6 1.16  Exit 0"
    gate = "Gate OK"
    started = "Start OK  L2  OK"
    details = "IMS 1 P6 F6 IP1"
    proxies = "Proxy 4/6/N 0/1/0"
    # Extra reads on 1.16 before profile creation, beyond the 0.24 path.
    extra_reads = 0

    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("temporary modem profile", t.dialogs[0])
        self.assertCountEqual(t.tables, t.freed)
        self.assertCountEqual(t.opened, t.closed)
        self.assertFalse(t.live_clients)
        t.clean()
        for secret in (
            "PRIVATE",
            self.label.decode(),
            str(int.from_bytes(HANDLE, "little")),
        ):
            self.assertNotIn(secret, t.msg + log + "".join(t.debug))
        s = t.dialogs[1]
        self.assertLessEqual(len(s.splitlines()), 11)
        self.assertLessEqual(max(map(len, s.splitlines())), 30)
        return s

    def success(self, t):
        s = self.check(t)
        self.assertEqual(t.actions(), [39, 32, 33, 41])
        self.assertEqual(
            s.splitlines(),
            [
                self.heading,
                self.gate,
                "Temp OK P6 Verified 1",
                self.started,
                self.details,
                "PCO 1  IM 1",
                self.proxies,
                "Stop OK  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )
        self.assertFalse(t.temp or t.connected)
        self.assertTrue(t.removed)

    def test_success(self):
        self.success(self.sim())

    @unittest.skipUnless(
        DLL.is_file() and Q_PATH.is_file(), "Prepare original 925 QCCI and QMUX"
    )
    def test_factory(self):
        t = self.factory()
        self.success(t)
        self.assertEqual(t.waits.count(45000), 1)
        self.assertEqual(t.waits.count(15000), 1)

    @unittest.skipUnless(
        DLL.is_file() and Q_PATH.is_file(), "Prepare original 925 QCCI and QMUX"
    )
    def test_factory_failures(self):
        t = self.factory()
        t.scenario[1, 16, 0x20] = tlv(1, bytes(4)) + ERROR
        self.assertIn("Reason 2  6/27", self.check(t, 2))
        self.assertEqual(t.actions(), [39, 32, 41])
        t = self.factory()
        t.case = "lost-start"
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [39, 32])
        self.assertTrue(t.temp and t.connected)
        self.assertEqual(t.waits.count(45000), 1)

    def test_024_handset_rejection(self):
        t = self.sim()
        t.scenario[1, 16, 0x20] = UNKNOWN_CAUSE
        s = self.check(t, 2)
        self.assertEqual(t.actions(), [39, 32, 41])
        self.assertTrue(t.removed)
        self.assertEqual(
            s.splitlines(),
            [
                self.heading.replace("Exit 0", "Exit 2"),
                self.gate if t.variant == "Trial" else "Gate OK  Limit 0/0",
                "Temp OK P6 Verified 1",
                "Start Q14" if t.variant == "Trial" else "Start Q14  37ms",
                "Reason 1  2/204",
                "Stop -  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )

    def test_user_cancel(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = self.sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.trace or t.loaded or t.opened or t.tables)

    def test_preflight(self):
        for case in (
            "duplicate",
            "short",
            "route-error",
            "access",
            "no-ip",
            "no-routes",
        ):
            t = self.sim(case)
            self.assertIn("No start", self.check(t, 1))
            self.assertFalse(t.actions())
        for key, raw in [
            ((3, 16, 0x24), error(3)),
            ((3, 16, 0x24), HOME.replace(tlv(16, b"\1"), tlv(16, b"\0"))),
            ((3, 16, 0x24), HOME.replace(tlv(16, b"\1"), b"")),
            ((3, 16, 0x24), HOME.replace(b"\2\1\10", b"\2\1\5")),
            ((9, 16, 0x2F), OK),
            ((9, 16, 0x2F), OK + tlv(16, b"\1" + bytes(7))),
            ((1, 16, 0x22), UP),
            ((1, 16, 0x22, 2), UP),
            ((1, 17, 0x22), UP),
            ((1, 19, 0x22), DOWN),
            ((1, 19, 0x2D), ACTIVE.replace(tlv(31, b"\0\1"), tlv(31, b"\0\2"))),
            ((1, 16, 0x4D), error(71)),
            ((1, 16, 0x2A), profile_list([1, 2, 3, 4, 5, 6])),
            ((1, 16, 0x2A), profile_list([1, 2, 3, 4, 4])),
            ((1, 16, 0x2A), profile_list([1, 2, 4, 5])),
            ((1, 16, 0x2A), OK + tlv(1, b"\1\0\1\6ab")),
        ]:
            with self.subTest(key=key):
                t = self.sim()
                t.scenario[key] = raw
                self.assertIn("No start", self.check(t, 1))
                self.assertFalse(t.actions())
        for case, rc in (("no-file", 15), ("denied", 10), ("export", 11)):
            t = self.sim(case)
            self.check(t, rc)
            self.assertFalse(t.trace)

    def test_profile_creation(self):
        t = self.sim()
        t.scenario[1, 16, 0x27] = error(82) + tlv(0xE0, b"\5\0")
        self.assertIn("Temp Q82 X5", self.check(t, 1))
        self.assertEqual(t.actions(), [39])
        for reply in (
            None,
            OK,
            OK + slot(0),
            OK + slot(1),
            OK + slot(5),
            OK + slot(255),
            OK + slot(6) + slot(7),
            OK + tlv(1, b"\1\6"),
            error(3) + slot(6),
        ):
            t = self.sim()
            t.scenario[1, 16, 0x27] = reply
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39])
        t = self.sim()
        t.slot = 17
        self.assertIn("P17 Verified 1", self.check(t))
        self.assertEqual(t.actions(), [39, 32, 33, 41])

    def test_profile_owner(self):
        for bad in (
            OK + PROFILE.replace(LABEL, b"x" * len(LABEL)),
            OK + PROFILE.replace(b"ims", b"foo"),
            OK + PROFILE + tlv(143, b"\1"),
            OK + PROFILE + tlv(16, LABEL),
            error(3),
        ):
            t = self.sim()
            t.scenario[1, 16, 0x2B] = bad
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39])
        t = self.sim()
        t.scenario[1, 16, 0x2B] = OK + PROFILE.replace(tlv(31, b"\1"), tlv(31, b"\0"))
        self.assertIn("Gate flags", self.check(t, 1))
        self.assertEqual(t.actions(), [39, 41])
        t = self.sim()
        t.scenario[1, 16, 0x2B, 3] = OK + PROFILE.replace(b"ims", b"foo")
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [39, 32, 33])
        self.assertTrue(t.temp)
        t = self.sim()
        t.scenario[1, 16, 0x2A, 4] = profile_list([1, 2, 3, 4, 5, 6, 7])
        self.check(t, 4)
        self.assertEqual(t.actions(), [39, 32, 33])

    def test_late_guard(self):
        for key, value, rc in [
            ((3, 16, 0x24, 2), error(3), 1),
            ((9, 16, 0x2F, 2), OK, 1),
            ((1, 19, 0x22, 2), DOWN, 4),
            ((1, 16, 0x22, 3 + self.extra_reads), UP, 1),
            ((1, 16, 0x22, 4 + self.extra_reads), UP, 1),
            ((1, 16, 0x2B, 2), error(3), 1),
        ]:
            t = self.sim()
            t.scenario[key] = value
            self.assertIn("No start", self.check(t, rc))
            self.assertEqual(t.actions(), [39, 41])
        t = self.sim()
        t.scenario[1, 16, 0x22, 3 + self.extra_reads] = UP
        t.scenario[1, 16, 0x22, 4 + self.extra_reads] = UP
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [39])

    def test_call_failed(self):
        t = self.sim()
        t.scenario[1, 16, 0x20] = ERROR
        s = self.check(t, 2)
        self.assertIn("Start Q14", s)
        self.assertIn("Reason 2  6/27", s)
        self.assertEqual(t.actions(), [39, 32, 41])
        self.assertNotIn("Stop OK", s)
        t = self.sim()
        t.scenario[1, 16, 0x20] = error(14) + tlv(17, struct.pack("<Hh", 3, -4))
        self.assertIn("Reason ?  3/-4", self.check(t, 2))

    def test_uncertain_start(self):
        for reply in (
            None,
            OK,
            OK + tlv(1, bytes(4)),
            OK + tlv(1, b"\xff" * 4),
            OK + tlv(1, b"abc"),
            OK + STOP + STOP,
            OK + STOP + b"\1",
            ERROR + STOP,
        ):
            t = self.sim()
            t.scenario[1, 16, 0x20] = reply
            s = self.check(t, 4)
            self.assertIn("CHECK CLEANUP", s)
            self.assertIn("Do not retry", s)
            self.assertEqual(t.actions(), [39, 32])
            self.assertTrue(t.temp)

    def test_runtime_failure_still_stops(self):
        for reply in (
            None,
            error(15),
            OK,
            OK + b"\1",
            live(6) + tlv(20, b"ims"),
            live(6).replace(b"ims", b"foo"),
            live(6).replace(tlv(46, b"\1PRIVATE-PROXY-IP"), tlv(46, b"\0")),
            live(6).replace(b"PRIVATE-PROXY-IP", bytes(16)),
            live(6).replace(tlv(37, b"PRIVATE-ADDRESS!" + b"\x40"), tlv(37, bytes(17))),
        ):
            t = self.sim()
            t.scenario[1, 16, 0x2D] = reply
            self.assertIn("Stop OK  Down 1", self.check(t, 3))
            self.assertEqual(t.actions(), [39, 32, 33, 41])
        t = self.sim()
        t.scenario[1, 16, 0x22, 5 + self.extra_reads] = error(3)
        self.check(t, 3)
        self.assertEqual(t.actions(), [39, 32, 33, 41])

    def test_teardown(self):
        for k in (7, 8):  # rechecks on both 1.16 clients
            t = self.sim()
            t.scenario[1, 16, 0x22, k + self.extra_reads] = UP
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32, 33])
            self.assertTrue(t.temp)
        for failure in (None, error(3), OK + OK):
            t = self.sim()
            t.scenario[1, 16, 0x21] = failure
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32, 33])
            self.assertTrue(t.temp and t.connected)
        t = self.sim()
        for k in range(6, 10):
            t.scenario[1, 16, 0x22, k + self.extra_reads] = UP
        self.assertIn("Stop OK  Down 0", self.check(t, 4))
        self.assertEqual(t.actions(), [39, 32, 33])
        t = self.sim()
        t.scenario[1, 16, 0x22, 6 + self.extra_reads] = UP
        self.assertIn("Down 1", self.check(t))
        for key, value in [
            ((1, 16, 0x29), None),
            ((1, 16, 0x29), error(3)),
            ((1, 16, 0x2A, 5), profile_list([1, 2, 3, 4, 5, 6])),
        ]:
            t = self.sim()
            t.scenario[key] = value
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32, 33, 41])

    def test_primary(self):
        for case in ("open-error", "route-change", "bad-release"):
            t = self.sim(case)
            self.assertIn("Do not retry", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32, 33, 41])
        for k in (3, 4):
            t = self.sim()
            t.scenario[1, 19, 0x22, k] = DOWN
            self.assertIn("P1 check", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32, 33, 41])
