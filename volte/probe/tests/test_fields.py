"""Verify the 0.16 allowlist with raw request traps and stock QCCI transport."""

import unittest

from test_arm import tlv
from test_calls import CNG, Phone15
from test_radio import OK, Stock13
from test_status import error
from test_stock import DLL

MODEM = "qcdsp28960.mbn"
PLAN = [
    (2, 0x23, b""),
    (9, 0x41, tlv(0x13, b"\1")),
    (9, 0x1F, tlv(1, b"\x41\0")),
    (9, 0x1F, tlv(1, b"\x2f\0")),
    (9, 0x1F, tlv(1, b"\x20\0")),
]


def flags(tag, *data):
    return tlv(tag, bytes([len(data), *data]))


class Phone16(Phone15):
    variant = "Fields"
    names = (MODEM,)

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.direct = [
            OK + tlv(1, b"PRIVATE 14.15.000-PHONE"),
            OK + tlv(19, b"\3"),
            OK + flags(16, 8, 0) + flags(17, 0, 1),
            OK + flags(16, 0) + flags(17, 1),
            OK + flags(16, 65, 1) + flags(17, 0, 2),
        ]

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_send_raw_msg_sync":
            i = len(self.requests)
            frame = (a - 1000, b, bytes(self.u.mem_read(c, d)))
            assert frame == PLAN[i] and p[1] == 16384 and p[3] == 2000
            self.requests.append(frame)
            if self.case == "transport" and i == 2:
                return -3
            blob = self.direct[i]
            self.u.mem_write(p[0], blob)
            self.put(p[2], 16385 if self.case == "oversize" and i == 4 else len(blob))
            return 0
        rc = super().dispatch(name, a, b, c, d, p)
        if name == "qmi_client_get_service_list" and self.case == "rm892":
            self.put(b, 0x100101)
        return rc


class Stock16(Stock13, Phone16):
    variant = "Fields"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == CNG:
            return Phone16.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        service, operation, body = PLAN[len(self.frames)]
        assert (sid, msg) == (service, operation)
        return body


class FieldTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertFalse(t.provider or t.live or t.hash)
        self.assertEqual(t.resolved, [])
        self.assertEqual(t.calls, [])
        if isinstance(t, Stock16):
            self.assertEqual(
                [(s, m) for s, m, _ in t.frames], [(s, m) for s, m, _ in PLAN]
            )
        else:
            self.assertEqual(
                t.requests,
                [] if t.case in {"denied", "export", "empty", "no-open"} else PLAN,
            )
        for marker in ("PRIVATE", "PHONE", "81ba696b", "123456789"):
            self.assertNotIn(marker, log + t.msg + "".join(t.debug))
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 10)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        return t.msg

    def test_screen(self):
        t = Phone16("rm892")
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "925 SG modem diff",
                "DMS 1.16  23 OK",
                "Rev 14.15.000 1",
                "VOICE 1.16  TTY OK  1",
                "Fields 41 OK  T/D 1/0",
                "Fields 2F OK  Info 1",
                "Fields 20 OK",
                "Type 1   Service 1",
                "Audio 1   Video 0",
                "Rel 0/0  Exit 0",
            ],
        )
        self.assertEqual(t.files, [MODEM])
        self.check(Phone16(app=False))
        self.check(Phone16("multiple"))

    def test_rm892_result(self):
        class Match(Phone16):
            def dispatch(self, name, a, b, c, d, p):
                rc = super().dispatch(name, a, b, c, d, p)
                if name == "BCryptFinishHash":
                    self.u.mem_write(
                        b,
                        bytes.fromhex(
                            "81ba696b2ce4393bbab36d3f55e4eb29e81d6500c32310ad2afd1660cf7670d0"
                        ),
                    )
                return rc

        t = Match("rm892")
        t.direct[0] = OK + tlv(1, b"PRIVATE")
        t.direct[2:] = [error(71)] * 3
        self.assertEqual(
            self.check(t, 1).splitlines(),
            [
                "925 SG modem same",
                "DMS 1.16  23 OK",
                "Rev 14.15.000 0",
                "VOICE 1.16  TTY OK  1",
                "Fields 41 Q71  T/D ?/?",
                "Fields 2F Q71  Info ?",
                "Fields 20 Q71",
                "Type ?   Service ?",
                "Audio ?   Video ?",
                "Rel 0/0  Exit 1",
            ],
        )

    def test_unsupported(self):
        t = Phone16()
        t.direct[2:] = [error(71)] * 3
        self.assertIn("Fields 41 Q71  T/D ?/?", self.check(t, 1))
        self.assertIn("Fields 2F Q71  Info ?", t.msg)
        self.assertIn("Fields 20 Q71\nType ?   Service ?\nAudio ?   Video ?", t.msg)
        self.assertIn("TTY OK  1", t.msg)

    def test_direction_and_missing(self):
        t = Phone16()
        t.direct[1:] = [
            OK,
            OK + flags(17, 255, 255),
            OK + flags(16, 255),
            OK + flags(18, 255, 255),
        ]
        self.assertIn("TTY OK  0", self.check(t))
        for text in ["T/D ?/?", "Info ?", "Type ?   Service ?", "Audio ?   Video ?"]:
            self.assertIn(text, t.msg)
        for mask, out in [
            (flags(16), "Type ?   Service ?\nAudio ?   Video ?"),
            (flags(16, 1), "Type 1   Service 0\nAudio ?   Video ?"),
            (flags(16, 64, 2), "Type 0   Service 1\nAudio 0   Video 1"),
            (flags(16, *([0] * 32)), "Type 0   Service 0\nAudio 0   Video 0"),
        ]:
            t = Phone16()
            t.direct[4] = OK + mask + tlv(33, b"PRIVATE")
            self.assertIn(out, self.check(t))

    def test_bad(self):
        for data in [
            OK + tlv(16, b""),
            OK + tlv(16, b"\2\1"),
            OK + tlv(16, b"\0\0"),
            OK + flags(16, *([1] * 33)),
            OK + flags(16, 65, 1) * 2,
            OK + OK,
            OK + flags(16, 65, 1) + tlv(17, b"\1"),
            OK + flags(16, 65, 1) + b"x",
            flags(16, 65, 1),
            tlv(2, b"\0\0\1\0"),
        ]:
            t = Phone16()
            t.direct[4] = data
            self.assertIn("Fields 20 bad\nType ?   Service ?", self.check(t, 1))
            self.assertIn("Audio ?   Video ?", t.msg)
        t = Phone16()
        t.direct[0] = OK + tlv(1, b"14.15.000") * 2
        t.direct[1] = OK + tlv(19, b"\3\0")
        self.assertIn("23 bad\nRev 14.15.000 ?", self.check(t, 1))
        self.assertIn("TTY bad  ?", t.msg)
        self.assertIn("Type 1   Service 1", t.msg)

    def test_revision(self):
        for val, expected in [
            (b"14.15.000", 1),
            (b"X14.15.000", 1),
            (b"114.15.000", 0),
            (b"14.15.000.1", 0),
            (b"14.15.0000", 0),
            (b"PRIVATE", 0),
            (b"123456789", 0),
        ]:
            t = Phone16()
            t.direct[0] = OK + tlv(1, val)
            self.assertIn("Rev 14.15.000 " + str(expected), self.check(t))
        for val in [b"", bytes(257)]:
            t = Phone16()
            t.direct[0] = OK + tlv(1, val)
            self.assertIn("Rev 14.15.000 ?", self.check(t, 1))

    def test_failures(self):
        for case, part, rc in [
            ("access", "modem W5", 1),
            ("read-failed", "modem W5", 1),
            ("no-hash", "modem W127", 1),
            ("hash-err", "modem HC0000001", 1),
            ("denied", "Exit 10", 10),
            ("export", "Exit 11", 11),
            ("empty", "VOICE -", 1),
            ("no-open", "VOICE -", 1),
            ("transport", "Fields 41 T-3", 1),
            ("oversize", "Fields 20 bad", 1),
            ("release-failed", "Exit 1", 1),
            ("no-file", "Exit 15", 15),
        ]:
            with self.subTest(case=case):
                self.assertIn(part, self.check(Phone16(case), rc))

    @unittest.skipUnless(DLL.is_file(), "Prepare 925 QCCI")
    def test_client(self):
        self.assertIn("Audio 1   Video 0", self.check(Stock16("reply")))
