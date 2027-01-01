"""0.37. All numbers are synthetic. Emulated picker and intercepted requests only."""

import unittest

from test_arm import tlv, word
from test_call_watch import row, snapshot
from test_directory import Q_PATH
from test_lte_trial import (
    DIAL,
    END,
    NAS,
    REJECT,
    REQUESTS,
    Original,
    Sim,
    TapEnd,
    serving,
)
from test_outgoing import CLIENT4, CLIENT8, S4, S800, Radio, codec
from test_stock import DLL


class Current(Sim):
    variant = "International"


class Stock(Original):
    variant = "International"


class Interactive(TapEnd):
    variant = "International"


def dial(number):
    return (
        tlv(1, number.encode("ascii"))
        + tlv(16, b"\0")
        + tlv(22, word(6))
        + tlv(24, word(3) + word(0))
    )


def select(phone, raw, expected):
    phone.pick = raw
    phone.expected_display = expected
    phone.expected_bodies = {**REQUESTS, DIAL: dial(expected)}
    phone.frame_sizes = (7, 11, 7 + len(phone.expected_bodies[DIAL]))
    return phone


US = "+12025550123"
MAXIMUM = "+1" + "2" * 14
NUMBERS = (
    (" +1 (202) 555-0123 ", US),
    ("+44 20 7946 0123", "+442079460123"),
    ("+86\u00a010\u202f5555\u20110123", "+861055550123"),
    ("+39 06.5555.0123", "+390655550123"),
    ("+65 6123 4567", "+6561234567"),
    ("8123-4567", "81234567"),
    ("(020) 7946-0123", "02079460123"),
    ("555 0123", "5550123"),
    ("+1234567", "+1234567"),
    (MAXIMUM, MAXIMUM),
    (MAXIMUM[1:], MAXIMUM[1:]),
)


class DestinationTests(unittest.TestCase):
    def run_call(self, t, code=0):
        log = t.execute()
        self.assertEqual(t.exit, code, t.msg)
        self.assertEqual(t.trace.count(DIAL), 1)
        self.assertLessEqual(t.trace.count(END), 1)
        self.assertEqual(t.titles[:2], ["LTE call 0.37", "Confirm one call"])
        self.assertEqual(t.titles[-1], "Lumia QMI Probe 0.37")
        confirmation = t.dialogs[1]
        self.assertEqual(confirmation.splitlines()[0], f"Call {t.expected_display}?")
        self.assertIn("International rates", confirmation)
        self.assertEqual(
            "No country code added" in confirmation,
            not t.expected_display.startswith("+"),
        )
        image = t.u.mem_read(
            t.pe.OPTIONAL_HEADER.ImageBase, t.pe.OPTIONAL_HEADER.SizeOfImage
        )
        for value in (t.pick, t.expected_display):
            self.assertNotIn(value, log + "".join(t.debug + t.dialogs[2:]))
            for encoding in ("utf-16le", "utf-8"):
                self.assertNotIn(value.encode(encoding), image)
        return t.dialogs[-1]

    def test_display_and_wire(self):
        for raw, expected in NUMBERS:
            with self.subTest(length=len(expected), prefix=expected[0]):
                result = self.run_call(select(Current(), raw, expected))
                self.assertIn("IP+LTE 1  Talk 1", result)

    def test_all_destination_lengths(self):
        for digits in range(7, 16):
            for prefix in ("", "+"):
                value = prefix + "207945155012304"[:digits]
                with self.subTest(length=digits, prefix=prefix):
                    self.run_call(select(Current(), value, value))

    def test_invalid_never_offered(self):
        for value in (
            "",
            "+",
            "123456",
            "+123456",
            "00" + US[1:],
            "+0" + US[1:],
            MAXIMUM + "3",
            MAXIMUM[1:] + "3",
            " " * 64 + US,
            US + "#",
            "*31#" + US,
            US + ";ext=5",
            US + ",1",
            US + "x2",
            "tel:" + US,
            "+" + US,
            "12" + US,
            US + "\n",
            US + "\u200b",
            "+44 (0) 20 7946 0123",
            "(0)1234567",
            "((" + US[1:] + "))",
            US + "(",
            US + ")",
            US + "()",
            "+1 (202 555-0123",
            "１２３４５６７８",
        ):
            with self.subTest(value=value):
                t = Current()
                t.pick = value
                t.execute()
                self.assertFalse(t.trace or t.opens or hasattr(t, "worker"))
                self.assertIn("No call. Picker 5", t.msg)
                self.assertNotIn("Confirm one call", t.titles)

    def test_no_consent_or_end(self):
        for case in (
            "cancel",
            "none",
            "two",
            "decline",
            "picker-back",
            "back-confirm",
            "unknown",
            "ui-fail",
            "no-end",
            "too-early",
        ):
            with self.subTest(case=case):
                t = select(Current(case), MAXIMUM, MAXIMUM)
                self.assertEqual(t.execute(), "")
                self.assertFalse(t.trace or t.opens or hasattr(t, "worker"))
                self.assertNotIn(
                    MAXIMUM.encode(),
                    t.u.mem_read(
                        t.pe.OPTIONAL_HEADER.ImageBase, t.pe.OPTIONAL_HEADER.SizeOfImage
                    ),
                )

    def test_source_still_checked(self):
        for packet in (
            serving(home=0),
            serving(mcc=310),
            serving(rat=5),
            serving(reg=0),
        ):
            t = select(Current(), US, US)
            t.serving = packet
            t.execute()
            self.assertEqual(t.trace, [NAS])
        for case in ("stale", "busy"):
            t = select(Current(case), US, US)
            if case == "busy":
                t.pre = snapshot(row())
            t.execute()
            self.assertNotIn(DIAL, t.trace)

    def test_rejected_once(self):
        t = select(Current(), US, US)
        t.response = REJECT
        t.rows = []
        self.assertIn("Dial Q14", self.run_call(t, 2))
        self.assertNotIn(END, t.trace)

    def test_manual_and_timed_end(self):
        t = select(Interactive(), MAXIMUM, MAXIMUM)
        t.interleave()
        self.assertEqual(t.trace.count(DIAL), 1)
        self.assertEqual(t.trace.count(END), 1)
        self.assertIn("Stop OK tap  Idle 1", t.dialogs[-1])
        t = select(Current(), US, US)
        t.rows = []
        t.after = snapshot(row(1))
        self.assertIn("Stop OK auto  Idle 1", self.run_call(t, 3))
        self.assertEqual(t.end_at, 15000)

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_stock_transport(self):
        for raw, expected in (NUMBERS[0], NUMBERS[7], NUMBERS[-2]):
            t = select(Stock(), raw, expected)
            self.run_call(t)
            self.assertEqual([(sid, msg) for sid, msg, _ in t.frames], t.trace)
            # StockPhone checks the raw frame size and body in send().
            self.assertEqual(t.links, [0, 0])

    @unittest.skipUnless(
        all(p.is_file() for p in (S4, S800, CLIENT4, CLIENT8)), "Prepare both RILs"
    )
    def test_stock_codecs(self):
        for path, dll in [(S4, CLIENT4), (S800, CLIENT8)]:
            radio = Radio(dll)
            size, encode = codec(path, 32, 0)
            for _, expected in NUMBERS:
                wire = dial(expected)
                self.assertEqual(encode(radio.decode(9, 0, 32, wire, size)), wire)
