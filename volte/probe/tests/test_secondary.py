"""Probe 0.30 under ARM emulation. Only invented profile data in guest RAM."""

import unittest

import test_session as prior
from test_activation import listing
from test_arm import tlv, word
from test_directory import Q_PATH
from test_status import OK, error
from test_stock import DLL

LABEL = b"LQ30-123abcde"
APN = b"lq30-123abcde.invalid"
FIELDS = tlv(0xA1, APN) + tlv(0xA2, b"\0") + tlv(0xB0, LABEL)
CREATE = tlv(1, b"\1") + tlv(0x8F, b"\0") + FIELDS
GPP, OTHER = tlv(16, b"\0"), tlv(16, b"\1")
IDS = [0, 1, 2, 3, 4, 5, 7, 9, 31, 32, 101, 254]
LTE, EMPTY, CDMA = (0, 32), (1, 0x8000), (1, 1)


def system(*rows, preferred=0):
    values = b"".join(bytes([kind]) + word(rat) + word(0) for kind, rat in rows)
    return OK + tlv(16, bytes([preferred, len(rows)]) + values)


def slot(i):
    return tlv(1, bytes([1, i]))


class Lifecycle:
    variant = ""
    frame_sizes = (7, 11, 12, 14, 7 + len(CREATE))

    def __init__(self, *args):
        super().__init__(*args)
        self.slot = 103
        self.ids = IDS.copy()
        self.typed = {}
        self.observed = []
        self.reads = {}
        self.responses = {}
        self.target = None

    def payload(self, h, sid, i, msg):
        assert (sid, i) == self.live_clients[h]
        assert (sid, msg) in [
            (3, 0x24),
            (9, 0x2F),
            (1, 0x22),
            (1, 0x2D),
            (1, 0x6B),
            (1, 0x2A),
            (1, 0x2B),
            (1, 0x27),
            (1, 0x29),
        ]
        if sid != 1 or msg in (0x22, 0x2D):
            return super().payload(h, sid, i, msg)
        assert i in (16, 19)
        if i == 16 and msg == 0x6B:
            assert self.target is None
            self.target = h
        if msg == 0x6B:
            return b""
        if msg == 0x2A:
            # One extra initial 3GPP2 snapshot. All later pairs read type
            # 0 then type 1, even if the resulting sets arrive reordered.
            n = self.counts.get((1, i, msg), 0)
            kind = (n + int(i == 16)) % 2
            self.typed[h] = kind
            return OTHER if kind else GPP
        assert i == 16 and h == self.target
        if msg == 0x27:
            assert not self.temp and not self.removed
            return CREATE
        assert self.temp and self.slot not in self.ids
        if msg == 0x29:
            assert self.settings == 2
        return slot(self.slot)

    def answer(self, h, sid, i, msg):
        if sid != 1 or msg in (0x22, 0x2D):
            return super().answer(h, sid, i, msg)
        key = (sid, i, msg)
        self.trace.append((h, *key))
        self.counts[key] = self.counts.get(key, 0) + 1
        kind = self.typed[h] if msg == 0x2A else None
        k = (i, msg, kind)
        self.reads[k] = self.reads.get(k, 0) + 1
        self.observed.append((*k, self.reads[k]))
        if msg == 0x2B:
            self.settings += 1
        if msg == 0x27 and self.case == "lost-create":
            self.temp = True
            return None
        if (*k, self.reads[k]) in self.responses:
            return self.responses[(*k, self.reads[k])]
        if msg == 0x6B:
            return system(LTE, EMPTY)
        if msg == 0x2A:
            ids = self.ids + ([self.slot] if self.temp else [])
            if not kind:
                return prior.profile_list([4, 3, 5, 1, 2])
            return listing(1, ids if i == 16 else ids[::-1])
        if msg == 0x27:
            self.temp = True
            return OK + slot(self.slot)
        if msg == 0x2B:
            return OK + FIELDS + tlv(0x10, b"PRIVATE")
        assert msg == 0x29 and i == 16 and self.temp
        self.temp = False
        self.removed = True
        return OK


class Sim(Lifecycle, prior.Sim):
    pass


class Original(Lifecycle, prior.Original):
    pass


class SecondaryTests(unittest.TestCase):
    check = prior.SessionTests.check
    label = LABEL

    def success(self, t):
        s = self.check(t)
        self.assertEqual(t.actions(), [0x27, 0x29])
        self.assertTrue(t.removed)
        self.assertEqual(t.settings, 2)
        self.assertFalse(t.temp or t.issued or t.connected)
        self.assertEqual(
            s.splitlines(),
            [
                "3GPP2 test  Exit 0",
                "Gate OK",
                "Rows / LTE / other",
                "1.16 2/1/0   4.19 2/1/0",
                "Create OK",
                "New 1  Own 2",
                "v4 1  Label 1",
                "Drop OK  Lists OK",
                "P1 OK  Route OK",
                f"Release {len(t.closed)}/{len(t.opened)}",
            ],
        )
        self.assertEqual(t.reads[16, 0x2A, 1], 6)
        self.assertEqual(t.reads[19, 0x2A, 1], 4)

    def test_normal(self):
        self.success(Sim())

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare RM-892 inputs")
    def test_stock_client(self):
        self.success(Original())

    def test_cancel(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.opened or t.trace)

    def test_no_write(self):
        for case in ("short", "duplicate", "access", "route-error"):
            t = Sim(case)
            self.check(t, 1)
            self.assertFalse(t.actions())
        for key, bad in [
            ((3, 16, 0x24), prior.HOME.replace(tlv(16, b"\1"), tlv(16, b"\0"))),
            ((9, 16, 0x2F, 2), OK + tlv(16, b"\1")),
            ((1, 19, 0x2D), error(15)),
            ((1, 17, 0x22, 2), prior.UP),
        ]:
            t = Sim()
            t.scenario[key] = bad
            self.check(t, 1)
            self.assertFalse(t.actions())

    def test_guard_lists_and_network(self):
        for key, wire in [
            ((16, 0x2A, 1, 1), listing(1, IDS[:-1])),
            ((16, 0x2A, 1, 3), listing(1, IDS[:-1] + [99])),
            ((19, 0x2A, 1, 1), listing(1, IDS[:-1] + [102])),
            ((16, 0x2A, 0, 1), listing(0, [1, 2, 3, 4, 6])),
            ((19, 0x2A, 0, 1), listing(0, [1, 2, 3, 4, 5, 6])),
            ((16, 0x2A, 1, 1), listing(1, IDS[:-1] + [1])),
            ((16, 0x6B, None, 1), OK),
            ((16, 0x6B, None, 1), system(LTE) + tlv(16, b"\0\0")),
            ((19, 0x6B, None, 1), OK + tlv(16, b"\0\2" + bytes(9))),
            ((16, 0x6B, None, 1), system(LTE, CDMA)),
            ((19, 0x6B, None, 1), system(CDMA, LTE)),
        ]:
            t = Sim()
            t.responses[key] = wire
            self.check(t, 1)
            self.assertFalse(t.actions())

    def test_refusal_versus_ambiguous_allocation(self):
        t = Sim()
        t.responses[16, 0x27, None, 1] = error(81) + tlv(0xE0, b"\5\0")
        s = self.check(t, 2)
        self.assertIn("Create Q81 X5", s)
        self.assertIn("Drop -  Lists OK", s)
        self.assertEqual(t.actions(), [0x27])
        for reply in [
            None,
            OK,
            OK + slot(1),
            OK + slot(0),
            OK + slot(255),
            OK + prior.slot(103),
            error(81) + slot(103),
            OK + slot(103) * 2,
        ]:
            t = Sim()
            t.responses[16, 0x27, None, 1] = reply
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [0x27])
        t = Sim("lost-create")
        self.assertIn("CHECK CLEANUP", self.check(t, 4))
        self.assertTrue(t.temp)
        self.assertEqual(t.actions(), [0x27])

    def test_never_delete_unidentified_entry(self):
        for key, wire in [
            ((16, 0x2A, 1, 4), listing(1, IDS)),
            ((19, 0x2A, 1, 2), listing(1, IDS + [103, 104])),
            ((19, 0x2A, 1, 3), listing(1, IDS[:-1] + [103, 104])),
            ((16, 0x2A, 0, 4), listing(0, [1, 2, 3, 4, 7])),
            ((16, 0x2B, None, 1), OK + tlv(0xB0, LABEL)),
            ((16, 0x2B, None, 2), OK + FIELDS.replace(APN, b"PRIVATE")),
            ((16, 0x2B, None, 2), OK + FIELDS + tlv(0xA1, APN)),
            ((16, 0x2B, None, 2), None),
        ]:
            t = Sim()
            t.responses[key] = wire
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [0x27])
            self.assertTrue(t.temp)
        for key, wire in [((1, 16, 0x22, 3), prior.UP), ((9, 16, 0x2F, 3), error(3))]:
            t = Sim()
            t.scenario[key] = wire
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [0x27])

    def test_owned_dummy_apn_even_if_label_missing(self):
        for n in (1, 2):
            for fields, expected in [
                (FIELDS.replace(tlv(0xB0, LABEL), b""), "v4 1  Label 0"),
                (FIELDS.replace(LABEL, b"X" * len(LABEL)), "v4 1  Label 0"),
                (FIELDS.replace(tlv(0xA2, b"\0"), b""), "v4 0  Label 1"),
            ]:
                t = Sim()
                t.responses[16, 0x2B, None, n] = OK + fields
                s = self.check(t, 3)
                self.assertIn(expected, s)
                self.assertTrue(t.removed)
                self.assertIn("Drop OK  Lists OK", s)

    def test_restoration(self):
        for key, wire in [
            ((16, 0x29, None, 1), None),
            ((16, 0x29, None, 1), error(81)),
            ((16, 0x2A, 1, 6), listing(1, IDS + [103])),
            ((19, 0x2A, 1, 4), listing(1, IDS[:-1] + [99])),
            ((16, 0x2A, 0, 5), listing(0, [1, 2, 3, 4, 5, 6])),
        ]:
            t = Sim()
            t.responses[key] = wire
            self.assertIn("CHECK CLEANUP", self.check(t, 4))
            self.assertEqual(t.actions(), [0x27, 0x29])
        t = Sim("bad-release")
        self.assertIn("Exit 4", self.check(t, 4))
        t = Sim()
        t.scenario[1, 19, 0x2D, 4] = error(15)
        self.assertIn("P1 fail", self.check(t, 4))
