"""One 0.27 foreground Start in ARM emulation. Synthetic device I/O only."""

import unittest
from typing import ClassVar

import test_embedded as embedded
import test_ipv4 as old
import test_session as prior
from test_arm import tlv, word
from test_links import ACTIVE, IT, LIB
from test_status import OK, error

UT = IT + 0x6000
LABEL = b"LQ27-123abcde"
MAIN = b"RSTU"
TRIAL = old.ADDRESS
KEY = (1, 16, 0x2D)
ACTIONS = [0x27, 0x20, 0x21, 0x29]


class Settle:
    variant = "Samples"
    versions: ClassVar = {**prior.VERSIONS, 33: (1, 0)}
    runtime = staticmethod(old.observed4)

    def __init__(self, *args):
        super().__init__(*args)
        self.clock = 0xFFFFFFF0
        self.calls = 0
        self.start_duration = 156
        self.overshoot = 0
        self.delays = []
        self.address_reads = 0
        self.main = MAIN
        self.rows = [(MAIN, 55), (TRIAL, 63)]

    def payload(self, h, sid, i, msg):
        if sid == 33:
            assert (sid, i) == self.live_clients[h] and i == 16
            assert msg in (0x20, 0x21) and self.connected
            assert self.counts[KEY] == 3
            return b""
        raw = super().payload(h, sid, i, msg)
        if (
            (sid, i, msg) == (1, 19, 0x2D)
            and self.target in self.live_clients
            and self.connected
        ):
            assert h != self.target
            return tlv(16, word(0x19D01))
        return raw.replace(old.LABEL, LABEL)

    def answer(self, h, sid, i, msg):
        if sid == 33:
            self.scenario.setdefault((sid, i, msg), error(3))
        out = super().answer(h, sid, i, msg)
        if (
            (sid, i, msg) == (1, 19, 0x2D)
            and self.connected
            and self.target in self.live_clients
            and out == ACTIVE
            and self.main
        ):
            out += tlv(30, self.main)
        if out and sid == 1 and msg == 0x2B:
            return out.replace(old.LABEL, LABEL)
        return out

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            self.calls += 1
            if self.calls == 1:
                return 0x123ABCDE
            if self.calls == 2:
                return self.clock - self.start_duration
            return self.clock & 0xFFFFFFFF
        if name == "Sleep" and self.connected:
            assert 0 < a <= 4000
            self.delays.append(a)
            self.clock += a + self.overshoot
            return 0
        fn = "GetUnicastIpAddressTable"
        if name == "GetProcAddress" and a == LIB and self.string(b, False) == fn:
            assert self.connected
            return 0 if self.case == "missing" else self.trap(fn)
        if name == fn:
            assert a == 2 and self.connected
            self.address_reads += 1
            if self.case == "denied-table":
                return 5
            if self.case == "null-table":
                return 0
            if self.case == "slow":
                self.clock += 6500
            if self.case == "paced":
                self.clock += 250
            rows = self.rows
            if self.case == "late" and self.address_reads < 3:
                rows = rows[:1]
            self.put(UT, 4097 if self.case == "large" else len(rows))
            for j, (ip, index, *options) in enumerate(rows):
                row = UT + 8 + j * 80
                self.u.mem_write(row, bytes(80))
                self.put(row, 23 if "ipv6" in options else 2)
                self.u.mem_write(row + 4, ip[::-1])
                self.put(row + 32, index * 10)
                self.put(row + 36, int("stale" in options))
                self.put(row + 40, index)
                self.put(row + 52, 0 if "expired" in options else 300)
                self.put(row + 64, 1 if "tentative" in options else 4)
            self.put(b, UT)
            self.tables.append(UT)
            return 0
        return super().dispatch(name, a, b, c, d, p)


class Sim(Settle, old.Sim):
    pass


class Original(Settle, old.Original):
    pass


class Samples(unittest.TestCase):
    label = LABEL
    sim = Sim
    factory = Original
    heading = "IMS v4 P6  Exit 3"
    test_user_cancel = prior.SessionTests.test_user_cancel
    test_uncertain_start = prior.SessionTests.test_uncertain_start

    def check(self, t, rc=3):
        screen = prior.SessionTests.check(self, t, rc)
        self.assertIn("IPv4", t.dialogs[0])
        self.assertLessEqual(t.actions().count(0x20), 1)
        self.assertIsNone(t.guard)
        for raw in (TRIAL, MAIN, old.PROXY):
            for val in (raw, raw[::-1]):
                for secret in (
                    val.decode(),
                    str(int.from_bytes(val, "little")),
                    ".".join(map(str, val)),
                ):
                    self.assertNotIn(secret, t.msg + t.log.decode() + "".join(t.debug))
        return screen

    def normal(self, t):
        self.assertEqual(
            self.check(t).splitlines(),
            [
                self.heading,
                "Start OK  156ms  Read 3",
                "PCO 111 IM 000 Eq 000",
                "Proxy4 0/0/0 N 0/0/0",
                "V6 ?/?/?  t 4000ms",
                "Win P1 111 P6 222",
                "IMSA Q3/Q3 R?/? V?",
                "Stop OK  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )
        self.assertEqual(t.actions(), ACTIONS)
        self.assertEqual(t.delays, [1000, 3000])
        self.assertEqual(t.address_reads, 3)
        self.assertEqual(t.views, [(False, False), (True, False), (True, True)])
        self.assertFalse(t.temp or t.connected)
        self.assertEqual([m for _, s, _, m in t.trace if s == 33], [32, 33])

    def test_single_start(self):
        self.normal(self.sim())

    @unittest.skipUnless(
        prior.DLL.is_file() and prior.Q_PATH.is_file(), "Prepare RM-892 QCCI and QMUX"
    )
    def test_factory(self):
        t = self.factory()
        self.normal(t)
        self.assertEqual(t.waits.count(45000), 1)
        self.assertEqual(t.waits.count(15000), 1)

    def test_late_proxy_and_host_address(self):
        t = self.sim("late")
        t.scenario[*KEY, 3] = old.live4(6)
        t.scenario[33, 16, 32] = OK + tlv(16, b"\1") + tlv(18, word(2))
        t.scenario[33, 16, 33] = OK + tlv(17, word(2)) + tlv(20, word(1))
        s = self.check(t, 0)
        self.assertIn("Proxy4 0/0/1 N 0/0/0", s)
        self.assertIn("PCO 111 IM 001 Eq 000", s)
        self.assertIn("Win P1 111 P6 002", s)
        self.assertIn("IMSA OK/OK R1/2 V2", s)
        self.assertEqual(t.actions(), ACTIONS)

    def test_transient_does_not_pass_final_gate(self):
        t = self.sim()
        t.scenario[*KEY, 1] = old.live4(6)
        t.scenario[*KEY, 2] = old.observed4(6).replace(
            tlv(36, b"\0"), tlv(36, b"\1\7\0PRIVATE")
        )
        s = self.check(t)
        self.assertIn("Proxy4 1/0/0 N 0/1/0", s)
        self.assertIn("PCO 111 IM 100", s)
        self.assertEqual(t.actions(), ACTIONS)

    def test_filter_unrelated_unicast_rows(self):
        t = self.sim()
        t.rows = [
            (MAIN, 55),
            (TRIAL, 31),  # Wi-Fi
            (TRIAL, 42),  # Down
            (TRIAL, 63, "stale"),
            (TRIAL, 63, "expired"),
            (TRIAL, 63, "tentative"),
            (TRIAL, 63, "ipv6"),
            (TRIAL[::-1], 63),  # Wrong byte order
        ]
        self.assertIn("Win P1 111 P6 000", self.check(t))
        t = self.sim()
        t.rows += [(TRIAL, 55)]
        self.assertIn("Win P1 111 P6 333", self.check(t))

    def test_equal_ip_or_missing_control(self):
        t = self.sim()
        t.main = TRIAL
        t.rows = [(TRIAL, 55)]
        s = self.check(t)
        self.assertIn("Win P1 111 P6 111", s)
        self.assertIn("Eq 111", s)
        t = self.sim()
        t.main = None
        s = self.check(t)
        self.assertIn("Win P1 ??? P6 222", s)
        self.assertIn("Eq ???", s)
        t = self.sim()
        t.rows = []
        self.assertIn("Win P1 000 P6 000", self.check(t))

    def test_no_unicast_evidence(self):
        for case in ("null-table", "denied-table", "missing", "large"):
            t = self.sim(case)
            self.assertIn("Win P1 ??? P6 ???", self.check(t))
            self.assertEqual(t.actions(), ACTIONS)

    def test_clock_wrap_and_slow_queries(self):
        t = self.sim("paced")
        self.assertIn("t 4000ms", self.check(t))
        self.assertEqual(t.delays, [750, 2750])
        t = self.sim("slow")
        self.assertIn("Read 1", self.check(t))
        self.assertFalse(t.delays)
        self.assertFalse(any(sid == 33 for _, sid, _, _ in t.trace))
        self.assertEqual(t.actions(), ACTIONS)

    def test_missing_or_changed_trial_always_stops(self):
        for reply in (
            None,
            error(15),
            old.observed4(6) + tlv(30, TRIAL),
            old.observed4(6).replace(tlv(30, TRIAL), b""),
            old.observed4(6).replace(tlv(20, b"ims"), tlv(20, b"etc")),
            old.observed4(7),
        ):
            t = self.sim()
            t.scenario[*KEY, 2] = reply
            s = self.check(t)
            self.assertIn("Read 1", s)
            self.assertIn("Win P1 1-- P6 2--", s)
            self.assertEqual(t.actions(), ACTIONS)
            self.assertEqual(t.delays, [1000])
            self.assertFalse(any(sid == 33 for _, sid, _, _ in t.trace))
        t = self.sim()
        t.scenario[1, 16, 0x22, 6] = prior.DOWN
        self.assertIn("Read 0", self.check(t))
        self.assertEqual(t.actions(), ACTIONS)
        self.assertFalse(t.delays)

    def test_primary_or_route_failure_ends_observation(self):
        for case in ("route-change", "open-error", "bad-control"):
            t = self.sim(case)
            if case == "bad-control":
                t.scenario[1, 19, 0x2D, 3] = error(15)
            s = self.check(t, 4)
            self.assertIn("Do not retry", s)
            self.assertIn("Read 1", s)
            self.assertFalse(t.delays)
            self.assertEqual(t.actions(), ACTIONS)

    def test_optional_imsa_failure_still_stops(self):
        for reply, out in [(None, "T-3/-"), (b"\1", "bad/-")]:
            t = self.sim()
            t.scenario[33, 16, 32] = reply
            self.assertIn("IMSA " + out, self.check(t))
            self.assertEqual(t.actions(), ACTIONS)

    def test_preflight_refusal_and_rejection(self):
        for key, reply in [
            ((1, 16, 0x6C), embedded.limits(embedded.record(v4=1))),
            ((1, 16, 0x6C), OK),
            ((1, 16, 0x4D, 2), error(71)),
            ((1, 16, 0x22, 3), prior.UP),
        ]:
            t = self.sim()
            t.scenario[key] = reply
            self.assertIn("No start", self.check(t, 1))
            self.assertFalse(t.actions())
        t = self.sim()
        t.scenario[1, 16, 0x20] = prior.UNKNOWN_CAUSE
        self.assertIn("Reason 1  2/204", self.check(t, 2))
        self.assertEqual(t.actions(), [39, 32, 41])
        self.assertFalse(t.delays or t.address_reads)

    def test_failed_cleanup_supersedes_measurements(self):
        for msg, actions in [(0x21, ACTIONS[:-1]), (0x29, ACTIONS)]:
            t = self.sim()
            t.scenario[1, 16, msg] = None
            s = self.check(t, 4)
            self.assertIn("CHECK CLEANUP", s)
            self.assertIn("Do not retry", s)
            self.assertEqual(t.actions(), actions)
            self.assertTrue(t.temp)


class Observed27(unittest.TestCase):
    label = LABEL
    check = prior.SessionTests.check

    def test_handset_fields(self):
        t = Sim()
        t.start_duration = 250
        t.overshoot = 62
        t.rows = [(MAIN, 55)]
        self.assertEqual(
            self.check(t, 3).splitlines(),
            [
                "IMS v4 P6  Exit 3",
                "Start OK  250ms  Read 3",
                "PCO 111 IM 000 Eq 000",
                "Proxy4 0/0/0 N 0/0/0",
                "V6 ?/?/?  t 4062ms",
                "Win P1 111 P6 000",
                "IMSA Q3/Q3 R?/? V?",
                "Stop OK  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )
        self.assertEqual(t.actions(), ACTIONS)
