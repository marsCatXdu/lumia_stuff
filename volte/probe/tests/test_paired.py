"""Execute the paired foreground test on synthetic inventories in ARM RAM."""

import unittest
from collections import Counter

import test_ipv4_only as v4
import test_session as prior
from test_activation import Activation, listing, settings
from test_arm import tlv
from test_cellular import CFG
from test_cm_save import provision
from test_config import WWAN
from test_directory import Q_PATH
from test_idl import MBB
from test_secondary import CDMA, EMPTY, IDS, LTE, system
from test_status import OK, error
from test_stock import DLL

A, B = b"LA31-123abcde", b"LB31-123abcde"
FIELDS = (
    v4.PROFILE.replace(v4.LABEL, A),
    tlv(0xA1, b"ims") + tlv(0xA2, b"\0") + tlv(0xB0, B),
)
CREATE = (
    v4.CREATE.replace(v4.LABEL, A),
    tlv(1, b"\1") + tlv(0x8F, b"\0") + FIELDS[1],
)
PAIRS = (0x27, 0x27, 0x29, 0x29)


def slot(kind, index):
    return tlv(1, bytes((kind, index)))


def factory():
    a = {1: settings(0, b"net", 0)}
    a.update({i: settings(0, b"APN", 3) for i in range(2, 6)})
    b = {
        i: settings(1, b"APN", 2) if k < 3 else settings(1, b"other", 0)
        for k, i in enumerate(IDS)
    }
    return a, b


class Trial:
    variant = "Paired"
    create, fields = CREATE, FIELDS
    budget = 32_000_000
    frame_sizes = (7, 11, 12, 14, *(7 + len(x) for x in CREATE))

    def __init__(self, *args):
        super().__init__(*args)
        self.views = {}
        self.ids = [6, 103]
        self.profiles = factory()
        self.events = Counter()
        self.commands = []
        self.inject = {}
        self.request = None
        self.pair = None

    def payload(self, h, sid, i, msg):
        assert self.live_clients[h] == (sid, i)
        if sid != 1 or msg in (0x22, 0x2D):
            return super().payload(h, sid, i, msg)
        assert i in (16, 19)
        if msg == 0x6B:
            self.views.setdefault(i, h)
            self.target = self.views[16]
        assert self.views[i] == h
        self.kind, self.index = None, None
        raw = self.request
        if msg == 0x6B:
            return b""
        assert msg in (0x27, 0x29, 0x2A, 0x2B)
        self.kind = k = raw[3]
        assert k in (0, 1)
        if msg == 0x2A:
            return tlv(16, bytes([k]))
        if msg == 0x27:
            assert i == 16 and len(self.commands) == k
            assert self.ids[k] not in self.profiles[k]
            self.commands.append((msg, k))
            return self.create[k]
        self.index = j = raw[4]
        assert j in self.profiles[k]
        if msg == 0x29:
            assert i == 16 and j == self.ids[k]
            assert (msg, k) not in self.commands
            assert (0x27, k) in self.commands
            self.commands.append((msg, k))
        return slot(k, j)

    def answer(self, h, sid, i, msg):
        if sid != 1 or msg in (0x22, 0x2D):
            return super().answer(h, sid, i, msg)
        self.trace.append((h, sid, i, msg))
        k, j = self.kind, self.index
        key = (i, msg, k, j)
        self.events[key] += 1
        override = (*key, self.events[key])
        if override in self.inject:
            return self.inject[override]
        if msg == 0x6B:
            return system(LTE, EMPTY)
        profiles = self.profiles[k]
        if msg == 0x2A:
            return listing(k, sorted(profiles, reverse=i == 19))
        if msg == 0x2B:
            return profiles[j] + tlv(0x12, b"PRIVATE")
        if msg == 0x27:
            profiles[self.ids[k]] = OK + self.fields[k]
            if k:
                self.pair = tuple(d.copy() for d in self.profiles)
            if self.case == f"lost-create-{k}":
                return None
            return OK + slot(k, self.ids[k])
        assert msg == 0x29
        del profiles[j]
        return None if self.case == f"lost-delete-{k}" else OK


class Sim(Trial, prior.Sim):
    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_send_raw_msg_sync":
            self.request = bytes(self.u.mem_read(c, d))
        return super().dispatch(name, a, b, c, d, p)


class Original(Trial, prior.Original):
    def transport(self, name, a, b, c, d, p):
        if name == "send":
            self.request = bytes(self.u.mem_read(c + 7, d - 7))
        return super().transport(name, a, b, c, d, p)


class PairTests(unittest.TestCase):
    label = A

    def run_app(self, t, rc=0):
        screen = prior.SessionTests.check(self, t, rc)
        self.assertNotIn(B.decode(), screen + "".join(t.debug))
        self.assertFalse(t.connected or t.issued)
        return screen

    def success(self, t):
        s = self.run_app(t)
        self.assertEqual(tuple(t.actions()), PAIRS)
        self.assertEqual(t.commands, [(39, 0), (39, 1), (41, 1), (41, 0)])
        self.assertEqual(t.profiles, factory())
        for view in (16, 19):
            self.assertEqual(t.events[view, 0x2B, 0, t.ids[0]], 4)
            self.assertEqual(t.events[view, 0x2B, 1, t.ids[1]], 2)
        self.assertEqual(
            s.splitlines(),
            [
                "IPv4 pair  Exit 0",
                "Gate OK",
                "Read 17/17",
                "3GPP OK  3GPP2 OK",
                "1.16 A/B OK/OK",
                "4.19 A/B OK/OK",
                "Drop B OK  A OK",
                "Lists OK",
                "P1 OK  Route OK",
                "Release 36/36",
            ],
        )

    def test_pair(self):
        self.success(Sim())

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare 925 client")
    def test_factory_client(self):
        self.success(Original())

    def test_cancel_no_qmi(self):
        for case in ("null", "back", "cancel", "stranger", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.opened or t.trace)

    def test_preflight(self):
        for case in ("short", "duplicate", "access", "route-error"):
            t = Sim(case)
            self.run_app(t, 1)
            self.assertFalse(t.actions())
        for key, reply in [
            ((3, 16, 0x24), prior.HOME.replace(tlv(16, b"\1"), tlv(16, b"\0"))),
            ((9, 16, 0x2F, 2), OK + tlv(16, b"\1")),
            ((1, 19, 0x2D), error(15)),
            ((1, 17, 0x22, 2), prior.UP),
        ]:
            t = Sim()
            t.scenario[key] = reply
            self.run_app(t, 1)
            self.assertFalse(t.actions())

    def test_existing_or_incomplete(self):
        for key, reply in [
            ((19, 0x6B, None, None, 1), system(LTE, CDMA)),
            ((16, 0x6B, None, None, 1), system(LTE)),
            ((19, 0x6B, None, None, 2), system(EMPTY, EMPTY)),
            ((16, 0x2A, 0, None, 1), listing(0, [1, 2, 3, 4, 6])),
            ((19, 0x2A, 1, None, 1), listing(1, IDS[:-1] + [99])),
            ((16, 0x2A, 1, None, 3), listing(1, IDS[:-1] + [99])),
            ((19, 0x2B, 0, 4, 1), settings(0, b"IMS", 3, False)),
            ((16, 0x2B, 1, 0, 1), settings(1, b"ims", 0)),
            ((19, 0x2B, 1, 254, 1), settings(1, b"internet", 0) + tlv(0xB0, B)),
            ((16, 0x2B, 0, 1, 1), OK + tlv(0x11, b"\0")),
            ((16, 0x2B, 0, 1, 1), settings(0, b"x", 0) + tlv(0x11, b"\0")),
            ((19, 0x2B, 1, 1, 1), settings(1, b"ims\0private", 0)),
            ((16, 0x2B, 1, 31, 1), error(3)),
        ]:
            with self.subTest(key=key):
                t = Sim()
                t.inject[key] = reply
                self.run_app(t, 1)
                self.assertFalse(t.actions())

    def test_equal_typed_indices(self):
        t = Sim()
        t.ids[1] = 6
        self.success(t)

    def test_definite_rejection(self):
        for k in (0, 1):
            t = Sim()
            t.inject[16, 0x27, k, None, 1] = error(14) + tlv(0xE0, b"\1\0")
            self.run_app(t, 2)
            self.assertEqual(t.actions(), [39, 39, 41] if k else [39])
            self.assertEqual(t.profiles, factory())

    def test_no_guessed_drop(self):
        for k, wire in [
            (0, OK + slot(0, 1)),
            (0, OK + slot(1, 6)),
            (0, OK + slot(0, 255)),
            (1, OK + slot(1, 32)),
            (1, OK + slot(1, 0)),
            (1, error(3) + slot(1, 103)),
            (1, OK + slot(1, 103) * 2),
            (1, OK + slot(1, 103) + tlv(0xE0, b"\0\0")),
        ]:
            t = Sim()
            t.inject[16, 0x27, k, None, 1] = wire
            self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
            self.assertNotIn((41, k), t.commands)
            self.assertEqual(t.profiles, factory())

    def test_lost_replies(self):
        for k in (0, 1):
            t = Sim(f"lost-create-{k}")
            self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
            self.assertNotIn((41, k), t.commands)
            self.assertEqual(t.profiles[1 - k], factory()[1 - k])
            self.assertIn(t.ids[k], t.profiles[k])
            t = Sim(f"lost-delete-{k}")
            self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
            self.assertEqual(tuple(t.actions()), PAIRS)
            self.assertEqual(t.profiles, factory())

    def test_identity_failure_blocks_delete_for_that_family(self):
        for k, view, n, wire in [
            (0, 16, 1, FIELDS[0].replace(A, B)),
            (0, 19, 3, FIELDS[0].replace(b"ims", b"net")),
            (0, 16, 4, FIELDS[0].replace(A, B)),
            (1, 19, 1, FIELDS[1].replace(B, A)),
            (1, 16, 2, FIELDS[1].replace(b"ims", b"IMS")),
            (1, 19, 2, FIELDS[1].replace(tlv(0xB0, B), b"")),
        ]:
            t = Sim()
            t.inject[view, 0x2B, k, t.ids[k], n] = OK + wire
            self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
            self.assertNotIn((41, k), t.commands)
            self.assertEqual(t.profiles[1 - k], factory()[1 - k])

    def test_unsuitable_pair_with_proven_identity(self):
        for k, n, wire in [
            (0, 1, FIELDS[0].replace(tlv(17, b"\0"), tlv(17, b"\3"))),
            (0, 3, FIELDS[0] + tlv(0x2F, b"\1")),
            (0, 3, FIELDS[0].replace(tlv(31, b"\1"), b"")),
            (0, 3, FIELDS[0].replace(tlv(34, b"\1"), b"")),
            (1, 1, FIELDS[1] + tlv(0xA9, b"\0")),
            (1, 1, FIELDS[1] + tlv(0x8F, b"\1")),
            (1, 1, FIELDS[1].replace(tlv(0xA2, b"\0"), b"")),
            (1, 1, FIELDS[1].replace(tlv(0xA2, b"\0"), tlv(0xA2, b"\2"))),
        ]:
            t = Sim()
            t.inject[19, 0x2B, k, t.ids[k], n] = OK + wire
            self.run_app(t, 3)
            self.assertEqual(t.profiles, factory())
            self.assertEqual(t.actions(), [39, 41] if not k and n == 1 else list(PAIRS))

    def test_cleanup_requires_stable_context(self):
        t = Sim()
        t.scenario[9, 16, 0x2F, 4] = OK + tlv(16, b"\1")
        self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
        self.assertNotIn((41, 1), t.commands)
        self.assertEqual(t.profiles[0], factory()[0])
        t = Sim()
        t.inject[19, 0x2A, 1, None, 6] = listing(1, IDS[:-1] + [99, 103])
        self.assertIn("CHECK CLEANUP", self.run_app(t, 4))
        self.assertNotIn((41, 1), t.commands)

    def test_final_status(self):
        t = Sim()
        t.inject[16, 0x29, 1, 103, 1] = error(3)
        self.assertIn("Lists fail", self.run_app(t, 4))
        self.assertEqual(tuple(t.actions()), PAIRS)
        t = Sim()
        t.scenario[1, 19, 0x2D, 6] = error(15)
        self.assertIn("P1 fail", self.run_app(t, 4))
        self.assertIn("Release 35/36", self.run_app(Sim("bad-release"), 4))

    @unittest.skipUnless(
        all(p.is_file() for p in (DLL, CFG, MBB, WWAN)), "Prepare 925 inputs"
    )
    def test_staged_snapshot_in_windows_replay(self):
        # No handset data. Pass the app fixture at the instant of coexistence
        # and the independent provisioning fixture to the two stock converters.
        t = Sim()
        self.success(t)
        action, blob = provision()
        self.assertEqual(action, "add")
        for fail in (None, 0, 1):
            m = Activation(t.pair[1].copy())
            m.gpp = t.pair[0].copy()
            if fail is not None:
                (m.gpp, m.other)[fail][t.ids[fail]] = error(3)
            msg, body = m.activate(record=blob[0x158:], wire=system(LTE, EMPTY))
            if fail is None:
                self.assertEqual(msg, 0x20)
                self.assertEqual(body[0x31] + body[0x32], bytes(t.ids))
                m.finish(True)
                self.assertEqual(m.links, [1])
            else:
                self.assertEqual(msg, 0x28)
                self.assertEqual(body[1], bytes([fail, m.fallback if fail else 4]))
