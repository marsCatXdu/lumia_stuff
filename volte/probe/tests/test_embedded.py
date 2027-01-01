"""0.25 against the 0.24 session scenarios and RM-892 ARM client.
All responses, including any backoff data, are synthetic. No radio I/O.
"""

import unittest

import test_session as prior
from test_arm import tlv, word
from test_status import OK, error

GPP = tlv(1, b"\0")
LABEL = b"LQ25-123abcde"


def embedded_start(index):
    return prior.start(index) + tlv(0x35, b"\1")


def record(name=b"PRIVATE", v4=0, v6=0, t4=0, t6=0):
    return bytes([v4, v6]) + word(t4) + word(t6) + bytes([len(name)]) + name


def limits(*items):
    return OK + tlv(16, bytes([len(items)]) + b"".join(items))


class Embedded:
    variant = "Embedded"

    def __init__(self, *args):
        # Check timestamp subtraction across a tick counter wrap.
        self.ticks = iter([0x123ABCDE, 0xFFFFFFF0, 21])
        super().__init__(*args)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return next(self.ticks)
        return super().dispatch(name, a, b, c, d, p)

    def payload(self, h, sid, i, msg):
        if sid == 1 and msg == 0x6C:
            assert i == 16 and h == self.target
            return GPP
        raw = super().payload(h, sid, i, msg)
        if sid == 1:
            if msg == 0x20:
                return embedded_start(self.slot)
            if msg == 0x27:
                return raw.replace(prior.LABEL, LABEL)
        return raw

    def answer(self, h, sid, i, msg):
        if sid == 1 and msg == 0x6C:
            assert not self.connected
            self.scenario.setdefault((1, 16, 0x6C), limits(record()))
        out = super().answer(h, sid, i, msg)
        if out and sid == 1 and msg == 0x2B:
            return out.replace(prior.LABEL, LABEL)
        return out


class Sim(Embedded, prior.Sim):
    pass


class Original(Embedded, prior.Original):
    frame_sizes = (7, 11, 12, 14, 7 + len(prior.CREATE), 7 + len(embedded_start(6)))


class EmbeddedTests(prior.SessionTests):
    sim = Sim
    factory = Original
    label = LABEL
    heading = "IMS v6 E1 1.16  Exit 0"
    gate = "Gate OK  Limit 0/-"
    started = "Start OK  37ms  L2  OK"

    def test_backoff_blocks_before_creation(self):
        for reply in (
            limits(record(v4=1)),
            limits(record(v6=1)),
            limits(record(), record(b"ims", v6=1, t6=15000)),
            limits(record(b"", t4=5)),
            limits(record(t6=0x1000000)),
            limits(record(b"a" * 150, t4=1)),
        ):
            t = self.sim()
            t.scenario[1, 16, 0x6C] = reply
            self.assertIn("Gate backoff\nLimit 1/-", self.check(t, 1))
            self.assertFalse(t.actions() or t.temp)
            self.assertEqual(t.counts[1, 16, 0x6C], 1)

    def test_preflight_errors(self):
        for reply in (
            None,
            error(3),
            limits(record(v6=2)),
            OK + tlv(16, b""),
            OK + tlv(16, b"\1" + bytes(10)),
            OK + tlv(16, b"\1" + bytes(10) + b"\1"),
            OK + tlv(16, b"\0x"),
            error(71) + tlv(16, b"\0"),
            limits() + tlv(16, b"\0"),
            limits(record(b"z" * 151)),
            limits(*[record()] * 9),
        ):
            t = self.sim()
            t.scenario[1, 16, 0x6C] = reply
            self.assertIn("Gate backoff", self.check(t, 1))
            self.assertFalse(t.actions())

    def test_optional_status(self):
        for reply, expected in [
            (limits(), "0"),
            (limits(*[record()] * 8), "0"),
            (OK, "?"),
            (error(71), "Q71"),
            (error(94), "Q94"),
        ]:
            t = self.sim()
            t.scenario[1, 16, 0x6C] = reply
            self.assertIn(f"Limit {expected}/-", self.check(t))
            self.assertEqual(t.actions(), [39, 32, 33, 41])
            self.assertEqual(t.counts[1, 16, 0x6C], 1)

    def test_rejection_followup(self):
        for reply, expected in [
            (limits(record(v6=1)), "1"),
            (None, "T-3"),
            (OK, "?"),
            (error(3), "Q3"),
            (limits() + OK, "bad"),
        ]:
            t = self.sim()
            t.scenario[1, 16, 0x20] = prior.UNKNOWN_CAUSE
            t.scenario[1, 16, 0x6C, 2] = reply
            screen = self.check(t, 2)
            self.assertIn(f"Limit 0/{expected}", screen)
            self.assertIn("Reason 1  2/204", screen)
            self.assertEqual(t.actions(), [39, 32, 41])
            self.assertTrue(t.removed)
            ops = [m for h, sid, i, m in t.trace if h == t.target]
            self.assertEqual(
                [m for m in ops if m in (108, 39, 32, 41)], [108, 39, 32, 108, 41]
            )

    def test_no_status_after_ambiguous_start_or_busy_link(self):
        for reply in (None, prior.UNKNOWN_CAUSE):
            t = self.sim()
            t.scenario[1, 16, 0x20] = reply
            t.scenario[1, 16, 0x22, 5 + self.extra_reads] = prior.UP
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [39, 32])
            self.assertEqual(t.counts[1, 16, 0x6C], 1)

    @unittest.skipUnless(
        prior.DLL.is_file() and prior.Q_PATH.is_file(), "Prepare 925 QCCI and QMUX"
    )
    def test_factory_internal_204(self):
        t = self.factory()
        t.scenario[1, 16, 0x20] = tlv(1, bytes(4)) + prior.UNKNOWN_CAUSE
        t.scenario[1, 16, 0x6C, 2] = limits(record(b"ims", v6=1, t6=30000))
        s = self.check(t, 2)
        self.assertIn("Limit 0/1", s)
        self.assertIn("Reason 1  2/204", s)
        self.assertTrue(t.removed)
        self.assertEqual(t.actions(), [39, 32, 41])


class ObservedScreen(unittest.TestCase):
    label = LABEL
    check = prior.SessionTests.check

    def test_025_observed_screen(self):
        # Control for future trials. Reconstruct the reported fields only.
        t = Sim()
        t.ticks = iter([0x123ABCDE, 1000, 1015])
        t.scenario[1, 16, 0x20] = prior.UNKNOWN_CAUSE
        self.assertEqual(
            self.check(t, 2).splitlines(),
            [
                "IMS v6 E1 1.16  Exit 2",
                "Gate OK  Limit 0/0",
                "Temp OK P6 Verified 1",
                "Start Q14  15ms",
                "Reason 1  2/204",
                "Stop -  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )
        self.assertEqual(t.actions(), [39, 32, 41])
