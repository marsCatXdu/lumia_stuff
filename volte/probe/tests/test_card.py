"""Compare Windows and UIM card snapshots with no real SIM or subscriber data."""

import struct
import unittest

from test_arm import tlv, word
from test_radio import EQUIPMENT, OK, STATUS, Phone13, Stock13, error, ims
from test_stock import DLL

CARD = "RIL_GetCardInfo"
PLAN = [(11, 0x2F), (5, 0x48), (33, 0x20), (33, 0x21)]
REG = OK + tlv(0x10, b"\1") + tlv(0x12, word(2))
VOICE = OK + tlv(0x11, word(2)) + tlv(0x14, word(1))


def windows(kinds=(5, 7)):
    body = word(15) + word(0) + b"PRIVATE".ljust(12, b"X") + word(len(kinds))
    for kind in kinds:
        body += word(324) + word(0xFF) + word(0x12345678) + word(kind)
        body += (
            word(7)
            + b"PRIVATE".ljust(32, b"x")
            + word(7)
            + b"PRIVATE".ljust(256, b"y")
            + word(2)
            + bytes(8)
        )
    return word(4 + len(body)) + body


def slot(kinds=(2, 5), state=7, aid=b"PRIVATE"):
    data = bytes([1, 0, 0, 0, 0, len(kinds)])
    for k in kinds:
        data += bytes([k, state, 0, 0, 0, 0, len(aid)]) + aid + bytes(7)
    return data


def modem(kinds=(2, 5), state=7, aid=b"PRIVATE"):
    return OK + tlv(0x10, bytes(8) + b"\1" + slot(kinds, state, aid))


class Phone14(Phone13):
    variant = ""
    settings = CARD
    gets = ((EQUIPMENT, 0), (CARD, 0), (STATUS, 0))
    raw = PLAN

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.replies = [(1, word(4)), (1, windows()), ims(mask=1)]
        self.direct = [modem(), OK, REG, VOICE]


class Stock14(Stock13, Phone14):
    variant = ""


class CardTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(
            t.closed, int(t.case not in {"blocked", "missing", "init", "null"})
        )
        self.assertLessEqual(t.wait, 7150)
        self.assertIn("[end]", log + "".join(t.debug))
        for marker in ["PRIVATE", "305419896", "2882396451", "-1412570845"]:
            self.assertNotIn(marker, log + t.msg + "".join(t.debug))
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        if isinstance(t, Stock14):
            self.assertEqual([(s, m) for s, m, _ in t.frames], PLAN)
        else:
            self.assertEqual(
                t.requests,
                [] if t.case in {"denied", "export", "empty", "no-open"} else PLAN,
            )
        return t.msg

    def test_screen(self):
        t = Phone14("rm892")
        t.replies[1] = (1, windows((5,)))
        t.replies[2] = error(0x80004005)
        t.direct = [modem((2,))] + [
            tlv(2, struct.pack("<HH", 1, code)) for code in (52, 3, 3)
        ]
        self.assertEqual(
            self.check(t, 1).splitlines(),
            [
                "RIL OK  Radio OK",
                "Card OK   Apps 1",
                "Win USIM 1   ISIM 0",
                "IMS E80004005  Mask ?",
                "UIM 0.0  OK  Apps 1",
                "QMI USIM 1   ISIM 0",
                "Ready U/I 1/?",
                "WMS 1.16  48 Q52",
                "IMSA 0.0  Q3/Q3",
                "Reg ?/?   Voice ?/?",
                "Close OK   Exit 1",
            ],
        )
        self.check(Phone14(app=False))

    def test_independent(self):
        for case in ("ok", "multiple", "stray", "retry", "inline"):
            t = Phone14(case)
            t.replies[1] = (1, windows((3, 5)))
            t.direct[0] = (
                modem((2, 5), state=1, aid=bytes(32))
                + tlv(0x11, b"\1\0")
                + tlv(0x12, b"\1\1")
            )
            msg = self.check(t)
            for part in [
                "Win USIM 1   ISIM 0",
                "QMI USIM 1   ISIM 1",
                "Ready U/I 0/0",
                "Mask 1",
                "Reg 1/2   Voice 2/1",
            ]:
                self.assertIn(part, msg)
            self.assertEqual(len(t.calls), 3)
        t = Phone14()
        t.direct[0] = (
            OK
            + tlv(0x10, bytes(8) + b"\2" + slot((2,)) + slot((5,)))
            + tlv(0x12, b"\2\1\0")
        )
        self.assertIn("QMI USIM 1   ISIM 0", self.check(t))
        self.assertIn("Win USIM 1   ISIM 1", t.msg)
        for wk, qk in [((5, 1), (2, 0)), ((), ()), ((5, 99), (2, 99))]:
            t = Phone14()
            t.replies[1] = (1, windows(wk))
            t.direct[0] = modem(qk)
            self.assertEqual(self.check(t).count("ISIM ?"), 2)
        t = Phone14()
        t.direct[0] = modem(state=0)
        self.assertIn("Ready U/I ?/?", self.check(t))
        t = Phone14()
        t.direct[2:] = [OK, OK]
        self.assertIn("Reg ?/?   Voice ?/?", self.check(t))

    def test_bad_windows(self):
        a = windows()
        for bad in [
            a[:-1],
            a + b"z",
            a[:4] + word(4) + a[8:],
            a[:24] + word(9) + a[28:],
            a[:28] + word(323) + a[32:],
            a[:356] + word(1) + a[360:],
            windows((5,) * 10),
        ]:
            t = Phone14()
            t.replies[1] = (1, bad)
            self.assertIn("Win USIM ?   ISIM ?", self.check(t, 1))
            self.assertIn("QMI USIM 1   ISIM 1", t.msg)

    def test_bad_modem(self):
        a = modem()
        for bad in [
            a[:-1],
            a + OK,
            a + tlv(0x10, b""),
            OK,
            modem(aid=bytes(33)),
            modem((2,) * 9),
            OK + tlv(0x10, bytes(8) + b"\1" + slot()[:-1]),
            OK + tlv(0x10, bytes(8) + b"\1" + slot() + b"x"),
            OK + tlv(0x10, bytes(8) + b"\2" + slot()),
            a + tlv(0x12, b"\1\0"),
            a + tlv(0x12, b"\2\1"),
            a + tlv(0x12, b"\1\1") * 2,
            OK + tlv(0x10, bytes(9) + slot()),
            tlv(2, word(1)),
            tlv(2, word(1) + bytes(1)),
        ]:
            t = Phone14()
            t.direct[0] = bad
            self.assertIn("QMI USIM ?   ISIM ?", self.check(t, 1))
            self.assertIn("Ready U/I ?/?", t.msg)
            self.assertIn("Voice 2/1", t.msg)

    def test_unexpected_enums(self):
        t = Phone14()
        t.direct[2:] = [OK + tlv(0x12, b"ABCD"), OK + tlv(0x11, word(3))]
        self.assertIn("Reg ?/?   Voice ?/?", self.check(t, 1))

    def test_bad_ims(self):
        for reg, voice in [
            (REG + tlv(0x12, word(3)), VOICE + b"x"),
            (OK + tlv(0x10, b"\3"), OK + tlv(0x11, b"\1")),
        ]:
            t = Phone14()
            t.direct[2:] = [reg, voice]
            self.assertIn("Reg ?/?   Voice ?/?", self.check(t, 1))

    def test_failures(self):
        for case, detail, rc in [
            ("blocked", "RIL W5", 1),
            ("missing", "RIL W5", 1),
            ("init", "RIL H80070005", 1),
            ("timeout", "Card timeout", 1),
            ("submit", "Card S80070005", 1),
            ("close", "Close H80004005", 1),
            ("denied", "UIM -", 10),
            ("export", "UIM -", 11),
            ("empty", "UIM -", 1),
            ("no-open", "UIM -", 1),
            ("oversize", "bad/bad", 1),
            ("transport", "48 T-3", 1),
            ("release-failed", "Exit 1", 1),
            ("no-file", "Exit 15", 15),
        ]:
            with self.subTest(case=case):
                self.assertIn(detail, self.check(Phone14(case), rc))

    @unittest.skipUnless(DLL.is_file(), "Prepare RM-892 QCCI")
    def test_real_transport(self):
        self.check(Stock14("reply"))
