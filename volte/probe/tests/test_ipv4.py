"""Offline IPv4 comparison. All data and device accesses are simulated."""

import unittest

import test_embedded as previous
import test_session as prior
from test_arm import tlv
from test_status import OK, error

LABEL = b"LQ26-123abcde"
V4 = tlv(1, b"\4")
ADDRESS, PROXY = b"WXYZ", b"ABCD"


def start4(i):
    return tlv(20, b"ims") + tlv(25, b"\4") + tlv(49, bytes([i])) + tlv(0x35, b"\1")


def live4(i):
    return (
        OK
        + tlv(20, b"ims")
        + tlv(30, ADDRESS)
        + tlv(31, bytes([0, i]))
        + tlv(34, b"\1")
        + tlv(35, b"\1" + PROXY)
        + tlv(36, b"\0")
        + tlv(43, b"\4")
        + tlv(44, b"\1")
        + tlv(46, b"\0")
    )


class IPv4:
    variant = "IPv4"
    runtime = staticmethod(live4)

    def __init__(self, *args):
        self.guard = None
        self.views = []
        super().__init__(*args)

    def drop_client(self, h):
        if self.guard == h:
            self.guard = None
        return super().drop_client(h)

    def payload(self, h, sid, i, msg):
        if sid == 1 and msg == 0x4D and self.target is not None:
            assert h != self.target and self.guard is None
            assert i == 16 and self.live_clients[h] == (sid, i)
            assert self.target in self.live_clients
            self.guard = h
            self.views.append((self.temp, self.issued is not None))
            return prior.V6
        if h == self.guard:
            assert msg == 0x22 and sid == 1 and i == 16
        raw = super().payload(h, sid, i, msg)
        if sid == 1:
            if msg == 0x4D:
                assert self.target == h
                return V4
            if msg == 0x20:
                assert self.guard is None and self.views == [
                    (False, False),
                    (True, False),
                ]
                return start4(self.slot)
            if msg == 0x27:
                assert self.views == [(False, False)]
                return raw.replace(previous.LABEL, LABEL)
        return raw

    def answer(self, h, sid, i, msg):
        out = super().answer(h, sid, i, msg)
        if out and sid == 1 and msg == 0x2B:
            return out.replace(previous.LABEL, LABEL)
        return out


class Sim(IPv4, previous.Sim):
    pass


class Original(IPv4, previous.Original):
    pass


class IPv4Tests(previous.EmbeddedTests):
    sim = Sim
    factory = Original
    label = LABEL
    heading = "IMS v4 E1 1.16  Exit 0"
    details = "IMS 1 P6 F4 IP1"
    proxies = "Proxy 4/6/N 1/0/0"
    extra_reads = 1

    def check(self, t, rc=0):
        s = super().check(t, rc)
        self.assertIn("IPv4", t.dialogs[0])
        self.assertNotIn("IPv6", t.dialogs[0])
        self.assertIsNone(t.guard)
        self.assertLessEqual(t.actions().count(0x20), 1)
        if t.removed:
            self.assertEqual(t.views[-1], (True, t.issued is not None))
        for secret in (ADDRESS, PROXY):
            for value in (secret.decode(), str(int.from_bytes(secret, "little"))):
                self.assertNotIn(value, t.msg + "".join(t.debug))
        return s

    def success(self, t):
        super().success(t)
        self.assertEqual(t.views, [(False, False), (True, False), (True, True)])
        self.assertEqual(t.counts[1, 16, 0x4D], 4)

    def test_optional_status(self):
        # Now require a positively clear list. 0.25 established availability.
        for reply, expected in [(OK, "?"), (error(71), "Q71"), (error(94), "Q94")]:
            t = Sim()
            t.scenario[1, 16, 0x6C] = reply
            self.assertIn("Limit " + expected + "/-", self.check(t, 1))
            self.assertFalse(t.actions())
        for reply in (previous.limits(), previous.limits(*[previous.record()] * 8)):
            t = Sim()
            t.scenario[1, 16, 0x6C] = reply
            self.success(t)

    def test_v6_guard(self):
        for msg, idx, reply in [
            (0x4D, 2, error(71)),
            (0x4D, 2, None),
            (0x22, 3, prior.UP),
            (0x22, 3, None),
        ]:
            t = Sim()
            t.scenario[1, 16, msg, idx] = reply
            self.assertIn("Gate v6 guard", self.check(t, 1))
            self.assertFalse(t.actions())
        t = Sim()
        t.scenario[1, 16, 0x4D, 3] = error(3)
        self.assertIn("No start", self.check(t, 1))
        self.assertEqual(t.actions(), [39, 41])
        t = Sim()
        t.scenario[1, 16, 0x4D, 4] = None
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [39, 32, 33])
        t = Sim()
        t.scenario[1, 16, 0x22, 5] = prior.UP
        t.scenario[1, 16, 0x22, 7] = prior.UP
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertEqual(t.actions(), [39])

    def test_family_specific_fields(self):
        good = live4(6)
        extra = tlv(37, b"PRIVATE-ADDRESS!\x40")
        for reply in (good + extra, extra + good, good.replace(tlv(46, b"\0"), b"")):
            t = Sim()
            t.scenario[1, 16, 0x2D] = reply
            self.assertIn(self.details, self.check(t))
        for reply in (
            prior.live(6),
            good.replace(tlv(30, ADDRESS), extra),
            good.replace(tlv(30, ADDRESS), tlv(30, b"abc")),
            good.replace(ADDRESS, bytes(4)),
            good.replace(ADDRESS, b"\xff" * 4),
            good.replace(tlv(43, b"\4"), tlv(43, b"\6")),
            good.replace(tlv(31, b"\0\6"), tlv(31, b"\0\1")),
            good.replace(tlv(35, b"\1" + PROXY), b""),
            good.replace(PROXY, bytes(4)),
            good.replace(PROXY, b"\xff" * 4),
            good.replace(tlv(35, b"\1" + PROXY), tlv(35, b"\2" + PROXY)),
            good.replace(tlv(35, b"\1" + PROXY), tlv(35, b"\0")).replace(
                tlv(46, b"\0"), tlv(46, b"\1PRIVATE-PROXY-IP")
            ),
            good + tlv(30, ADDRESS),
        ):
            t = Sim()
            t.scenario[1, 16, 0x2D] = reply
            self.assertIn("Stop OK  Down 1", self.check(t, 3))
            self.assertEqual(t.actions(), [39, 32, 33, 41])


def observed4(i):
    # Reproduce the fields visible in the 0.26 screenshot with a synthetic IP.
    return (
        live4(i)
        .replace(tlv(44, b"\1"), tlv(44, b"\0"))
        .replace(tlv(35, b"\1" + PROXY), tlv(35, b"\0"))
        .replace(tlv(46, b"\0"), b"")
    )


class Observed26(unittest.TestCase):
    label = LABEL
    check = prior.SessionTests.check

    def test_handset_fields(self):
        t = Sim()
        t.ticks = iter([0x123ABCDE, 1000, 1156])
        t.scenario[1, 16, 0x2D] = observed4(6)
        self.assertEqual(
            self.check(t, 3).splitlines(),
            [
                "IMS v4 E1 1.16  Exit 3",
                "Gate OK  Limit 0/-",
                "Temp OK P6 Verified 1",
                "Start OK  156ms  L2  OK",
                "IMS 1 P6 F4 IP1",
                "PCO 1  IM 0",
                "Proxy 4/6/N 0/?/0",
                "Stop OK  Down 1",
                "Drop OK  List 1",
                "P1 OK Route OK",
                "Rel OK",
            ],
        )
        self.assertEqual(t.actions(), [39, 32, 33, 41])
