"""Verify an IPv4-only temporary profile. No live modem or Windows activation."""

import unittest

import test_session as prior
import test_settle as old
from test_arm import tlv
from test_ipv4 import start4
from test_status import OK

LABEL = b"LQ28-123abcde"
DUAL = tlv(17, b"\3")
V4 = tlv(17, b"\0")
PROFILE = prior.PROFILE.replace(prior.LABEL, LABEL).replace(DUAL, V4)
CREATE = tlv(1, b"\0") + PROFILE + tlv(143, b"\0")


class IPv4Only:
    variant = "Only"

    def payload(self, h, sid, i, msg):
        request = super().payload(h, sid, i, msg)
        if sid == 1 and msg == 0x27:
            assert request.replace(old.LABEL, LABEL).replace(DUAL, V4) == CREATE
            return CREATE
        if sid == 1 and msg == 0x20:
            assert request == start4(self.slot)
        return request

    def answer(self, h, sid, i, msg):
        out = super().answer(h, sid, i, msg)
        # Preserve injected malformed and wrong-type replies byte for byte.
        if (
            sid == 1
            and msg == 0x2B
            and out == OK + prior.PROFILE.replace(prior.LABEL, old.LABEL)
        ):
            return OK + PROFILE
        return out


class Sim(IPv4Only, old.Sim):
    pass


class Original(IPv4Only, old.Original):
    pass


class ProfileTests(old.Samples):
    sim = Sim
    factory = Original
    label = LABEL
    heading = "IMS v4 only P6  Exit 3"

    def check(self, t, rc=3):
        result = super().check(t, rc)
        self.assertIn("IPv4-only", t.dialogs[0])
        return result

    def test_explicit_pdp_required_twice(self):
        for n in (1, 2):
            for field in (DUAL, b"", tlv(17, b""), tlv(17, b"\2"), V4 + V4):
                t = Sim()
                t.scenario[1, 16, 0x2B, n] = OK + PROFILE.replace(V4, field)
                s = self.check(t, 1)
                self.assertIn("No start", s)
                self.assertEqual(t.actions(), [0x27, 0x29])
                self.assertTrue(t.removed)
                self.assertFalse(t.address_reads)

    def test_lost_ownership_never_deletes(self):
        t = Sim()
        t.scenario[1, 16, 0x2B, 3] = OK + PROFILE.replace(LABEL, old.LABEL)
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [0x27, 0x20, 0x21])
        self.assertTrue(t.temp)

    def test_assigned_index(self):
        t = Sim()
        t.slot = 17
        s = self.check(t)
        self.assertIn("IMS v4 only P17", s)
        self.assertIn("Win P1 111 P17 222", s)
        self.assertEqual(t.actions(), old.ACTIONS)


class Observed28(unittest.TestCase):
    label = LABEL
    check = prior.SessionTests.check

    def test_handset_fields(self):
        t = Sim()
        t.start_duration = 281
        t.overshoot = 62
        t.rows = [(old.MAIN, 55)]
        self.assertEqual(
            self.check(t, 3).splitlines(),
            [
                "IMS v4 only P6  Exit 3",
                "Start OK  281ms  Read 3",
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
        self.assertEqual(t.actions(), old.ACTIONS)
