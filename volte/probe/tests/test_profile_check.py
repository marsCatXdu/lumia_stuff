"""0.29 in ARM emulation with synthetic profiles. Never issue live QMI."""

import unittest

import test_active as old
from test_activation import LTE, listing, settings
from test_arm import tlv, word
from test_connection import encode
from test_directory import Q_PATH
from test_idl import DLL, MBB
from test_links import DOWN, UP
from test_status import OK, error

CONTROL, PRIMARY = 16, 19
GPP, OTHER = tlv(16, b"\0"), tlv(16, b"\1")


def index(i):
    return tlv(1, bytes([1, i]))


def side(i):
    return [(i, 0x22, b""), (i, 0x6B, b"")]


def commands(ids):
    return (
        side(CONTROL)
        + [(16, 0x2A, GPP), (16, 0x2A, OTHER)]
        + [(16, 0x2B, index(i)) for i in ids]
        + side(PRIMARY)
        + [(19, 0x2A, OTHER)]
    )


class Fixture:
    variant = "Check"
    budget = 5500000

    def __init__(self, *args):
        super().__init__(*args)
        self.calls = []
        self.ids2 = [0, 8, 32, 254]
        self.profiles = {
            0: settings(1, b"ims", 0, False),
            8: settings(1, b"APN", 2),
            32: settings(1, b"ims", 0, None),
            254: settings(1, b"PRIVATE", 0) + tlv(0x10, b"PRIVATE-OTHER"),
        }
        self.override = {}

    def expected(self, sid, msg):
        # Check bytes before allowing the factory client to synthesize a reply.
        assert sid == 1
        route, code, request = commands(sorted(self.ids2))[len(self.calls)]
        assert (route, code) == (self.active, msg)
        return request

    def respond(self, sid, msg, request):
        key = (self.active, msg, request)
        assert sid == 1 and self.active in (16, 19)
        self.calls.append(key)
        if key in self.override:
            return self.override[key]
        if msg == 0x22 or msg == 0x6B:
            assert not request
            if msg == 0x6B:
                return LTE
            return UP if self.active == 19 else DOWN
        if msg == 0x2A:
            if request == GPP:
                assert self.active == 16
                return listing(0, [4, 1, 5, 2, 3])
            assert request == OTHER
            return listing(1, self.ids2 if self.active == 19 else self.ids2[::-1])
        assert msg == 0x2B and self.active == 16
        i = request[-1]
        assert request == index(i) and i in self.ids2
        return self.profiles[i]


class Sim(Fixture, old.Sim):
    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_init" and self.case == "no-primary" and self.opens:
            return -4
        if name == "qmi_client_send_raw_msg_sync" and b == 0x2B:
            rc = super().dispatch(name, a, b, c, d, p)
            if self.case == "too-big":
                self.put(p[2], 16385)
            if self.case == "timeout2":
                return -9
            return rc
        return super().dispatch(name, a, b, c, d, p)


class Factory(Fixture, old.Original):
    pass


class CheckTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("No profile edits", t.dialogs[0])
        self.assertEqual(t.opens, t.released)
        self.assertFalse(t.tables)
        self.assertIsNone(t.active)
        t.clean()
        self.assertNotIn("PRIVATE", t.msg + log + "".join(t.debug))
        result = t.dialogs[1]
        self.assertLessEqual(len(result.splitlines()), 11)
        self.assertLessEqual(max(map(len, result.splitlines())), 30)
        return result

    def baseline(self, t):
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "1.16 / 4.19  Exit 0",
                "Link 1/2",
                "LTE row 1/1",
                "P1-5 only 1",
                "3GPP2 4/4  Same 1",
                "Read 4/4",
                "Missing 0",
                "ims v4 1  Off 1",
                "APN dual 1",
                "Release 2/2",
            ],
        )
        self.assertEqual(t.calls, commands([0, 8, 32, 254]))
        self.assertEqual(t.opens, [16, 19])

    def test_read_only(self):
        self.baseline(Sim())

    @unittest.skipUnless(
        DLL.is_file() and Q_PATH.is_file(), "Prepare 925 client and QMUX"
    )
    def test_original_client(self):
        t = Factory()
        self.baseline(t)
        self.assertEqual(t.links, [0, 3])

    @unittest.skipUnless(MBB.is_file() and DLL.is_file(), "Prepare RM-892 WDS codec")
    def test_oem_requests(self):
        for kind in (0, 1):
            self.assertEqual(encode(0x2A, word(1) + word(kind)), tlv(16, bytes([kind])))
        for i in [0, 8, 254]:
            self.assertEqual(encode(0x2B, word(1) + word(i)), index(i))

    def test_cancel_and_load(self):
        for case in ("cancel", "back", "null", "stranger", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.opens or t.calls or t.loaded or t.seen)
        for case, code in [("denied", 10), ("export", 11)]:
            t = Sim(case)
            self.check(t, code)
            self.assertFalse(t.opens or t.calls)

    def test_insufficient_evidence(self):
        for wire, line in [
            (OK, "Missing 1"),
            (OK + tlv(0xA1, b"ims"), "Missing 1"),
            (OK + tlv(0xA2, b"\0"), "Missing 1"),
            (settings(1, b"ims", 4), "Read 2/4  bad"),
            (settings(1, b"ims\0", 0), "Read 2/4  bad"),
            (settings(1, b"ims", 0) + tlv(0xA9, b"\1"), "Read 2/4  bad"),
            (settings(1, b"ims", 0, None) + tlv(0xA9, b"\2"), "Read 2/4  bad"),
            (error(3), "Read 2/4  Q3"),
        ]:
            t = Sim()
            t.profiles[32] = wire
            result = self.check(t, 1)
            self.assertIn(line, result)
            self.assertIn("ims v4 ?  Off 1+", result)
            self.assertIn("APN dual 1+", result)
        for case, code in [("too-big", "bad"), ("timeout2", "T-9")]:
            t = Sim(case)
            result = self.check(t, 1)
            self.assertIn("Read 0/4  " + code, result)
            self.assertEqual(t.calls, commands([0]))

    def test_observed_matches_survive_later_failure(self):
        t = Sim()
        t.profiles[254] = error(3)
        report = self.check(t, 1)
        self.assertIn("Read 3/4  Q3", report)
        self.assertIn("ims v4 1+  Off 1+", report)
        self.assertIn("APN dual 1+", report)

    def test_no_match_is_a_valid_result(self):
        t = Sim()
        t.ids2 = []
        self.assertIn("ims v4 0  Off 0", self.check(t))
        self.assertEqual(t.calls, commands([]))
        t = Sim()
        t.profiles[32] = settings(1, b"IMS", 0)
        self.assertIn("ims v4 0  Off 1", self.check(t))
        t = Sim()
        t.ids2 = list(range(16))
        t.profiles = {i: settings(1, b"APN", 2) for i in t.ids2}
        self.assertIn("APN dual 16", self.check(t))
        self.assertEqual(t.calls, commands(t.ids2))

    def test_list_handling(self):
        for wire, display in [
            (error(71), "Q71"),
            (OK, "bad"),
            (listing(0, [6]), "bad"),
            (listing(1, [2, 2]), "bad"),
            (listing(1, [255]), "bad"),
            (listing(1, [5]) + b"\1", "bad"),
            (OK + tlv(1, b"\1\1\2\4AA"), "bad"),
            (OK + tlv(1, b"\0\0"), "bad"),
        ]:
            t = Sim()
            t.override[16, 0x2A, OTHER] = wire
            result = self.check(t, 1)
            self.assertIn("3GPP2 " + display + "/4  Same ?", result)
            self.assertIn("ims v4 ?", result)
            self.assertEqual(t.calls, commands([]))
        t = Sim()
        t.ids2 = list(range(17))
        self.assertIn("Read 0/17  Limit", self.check(t, 1))
        self.assertEqual(t.calls, commands([]))
        t = Sim()
        t.override[19, 0x2A, OTHER] = listing(1, [1, 8, 32, 254])
        self.assertIn("Same 0", self.check(t, 1))
        t = Sim()
        t.override[16, 0x2A, OTHER] = OK + tlv(1, b"\1\1\x08\x07PRIVATE")
        t.override[19, 0x2A, OTHER] = listing(1, [8])
        self.assertIn("Same 1", self.check(t))

    def test_system_and_control(self):
        for wire, code, rc in [
            (OK, "bad", 1),
            (error(71), "Q71", 1),
            (OK + tlv(16, b"\0\0"), "0", 0),
            (OK + tlv(16, b"\0\1\0" + word(1) + word(0)), "0", 0),
            (OK + tlv(16, b"\0\2" + bytes(9)), "bad", 1),
            (OK + tlv(16, b"\0\2" + bytes(18)), "0", 0),
            (OK + tlv(16, b"\0\1\2" + bytes(8)), "bad", 1),
        ]:
            t = Sim()
            t.override[16, 0x6B, b""] = wire
            self.assertIn("LTE row " + code + "/1", self.check(t, rc))
        t = Sim()
        t.override[16, 0x2A, GPP] = listing(0, [1, 2, 3, 4, 6])
        self.assertIn("P1-5 only 0", self.check(t))

    def test_endpoint_and_release(self):
        for bad in [[], [16], [19], [16, 19, 16], [19, 19, 16]]:
            t = Sim()
            t.lists[1] = [t.endpoint(1, i) for i in bad]
            self.check(t, 12)
            self.assertFalse(t.opens)
        t = Sim("release-error")
        self.assertIn("Release -1", self.check(t, 1))
        self.assertEqual(t.opens, [16])
        t = Sim("no-primary")
        self.assertIn("Release 1/1", self.check(t, 13))
        self.assertEqual(t.opens, [16])

    def test_observed_029(self):
        # This screen is consistent with several different network arrays.
        from test_secondary import EMPTY, IDS, LTE, system

        for rows in ((LTE, EMPTY), (EMPTY,), ()):
            t = Sim()
            t.ids2 = IDS
            t.profiles = {
                i: settings(1, b"APN", 2) if k < 3 else settings(1, b"PRIVATE", 0)
                for k, i in enumerate(IDS)
            }
            for i in (16, 19):
                t.override[i, 0x6B, b""] = system(*rows)
            self.assertEqual(
                self.check(t).splitlines(),
                [
                    "1.16 / 4.19  Exit 0",
                    "Link 1/2",
                    "LTE row 0/0",
                    "P1-5 only 1",
                    "3GPP2 12/12  Same 1",
                    "Read 12/12",
                    "Missing 0",
                    "ims v4 0  Off 0",
                    "APN dual 3",
                    "Release 2/2",
                ],
            )
            self.assertEqual(t.calls, commands(sorted(IDS)))
