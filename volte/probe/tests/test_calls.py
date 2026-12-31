"""Run 0.15's ARM binaries with synthetic file, radio and CNG APIs."""

import hashlib
import unittest

from test_arm import tlv, word
from test_card import CARD, windows
from test_radio import EQUIPMENT, OK, Phone13, Stock13
from test_status import error
from test_stock import DLL

CNG, ALG, HASH, FILE = 0x7710, 0x7711, 0x7712, 0x7713
NAMES = ("WMRil.dll", "qccium8960.dll", "rilProxy.dll")
SYSTEM = "C:\\Windows\\System32\\"
SCREEN = [
    "RIL OK  Radio OK",
    "Card OK   Apps 2",
    "MF 1  USIM 1  ISIM 0",
    "925 SG  WMRil same",
    "QCCI same",
    "Proxy same",
    "VOICE 1.16  2F OK",
    "Calls 0   Talk 0",
    "IP 0   LTE 0",
    "IP+LTE 0   Talk 0",
    "Close OK  Rel 0  Exit 0",
]
RAW = [(9, 0x2F)]
READS = [(EQUIPMENT, 0), (CARD, 0)]


def row(kind=2, mode=4, state=3, key=1):
    return bytes([key, state, kind, 2, mode, 0, 0])


def calls(*rows):
    return OK + tlv(16, bytes([len(rows)]) + b"".join(rows))


class Phone15(Phone13):
    names = NAMES
    gets = READS
    settings = CARD
    raw = RAW
    variant = "Calls"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.replies = [(1, word(4)), (1, windows((2, 5)))]
        self.direct = [calls()]
        self.images = {s: b"PRIVATE" + s.encode() * 2001 for s in self.names}
        self.files = []
        self.live = None
        self.hash = None
        self.provider = False

    def dispatch(self, name, a, b, c, d, p):
        if name == "LoadLibraryExW" and self.string(a) == SYSTEM + "bcrypt.dll":
            assert b == c == 0
            return 0 if self.case == "no-cng" else CNG
        if name == "GetProcAddress" and a == CNG:
            fn = self.string(b, False)
            assert fn.startswith("BCrypt")
            if self.case == "no-hash" and fn == "BCryptCreateHash":
                return 0
            return self.trap(fn)
        if name == "BCryptOpenAlgorithmProvider":
            assert self.string(b) == "SHA256" and c == d == 0
            self.provider = True
            self.put(a, ALG)
            return 0
        if name == "BCryptCreateHash":
            assert self.provider and a == ALG and not self.hash
            assert c == d == 0 and not any(p[:3])
            self.hash = hashlib.sha256()
            self.put(b, HASH)
            return 0
        if name == "BCryptHashData":
            assert a == HASH and d == 0
            if self.case == "hash-err":
                return 0xC0000001
            self.hash.update(self.u.mem_read(b, c))
            return 0
        if name == "BCryptFinishHash":
            assert a == HASH and c == 32 and d == 0
            self.u.mem_write(b, self.hash.digest())
            return 0
        if name == "BCryptDestroyHash":
            assert a == HASH and self.hash
            self.hash = None
            return 0
        if name == "BCryptCloseAlgorithmProvider":
            assert a == ALG and b == 0 and not self.hash
            self.provider = False
            return 0
        if name == "CreateFileW" and b == 0x80000000:
            assert (
                self.live is None and c == 7 and d == 0 and tuple(p[:3]) == (3, 128, 0)
            )
            f = self.names[len(self.files)]
            assert self.string(a) == SYSTEM + f
            self.files.append(f)
            if self.case == "access" and f == self.names[0]:
                return -1
            self.live = f
            self.pos = 0
            return FILE
        if name == "ReadFile" and a == FILE:
            assert self.live and not p[0] and c == 16384
            if self.case == "read-failed":
                return 0
            chunk = self.images[self.live][self.pos : self.pos + c]
            self.pos += len(chunk)
            if chunk:
                self.u.mem_write(b, chunk)
            self.put(d, len(chunk))
            return 1
        if name == "CloseHandle" and a == FILE:
            assert self.live
            self.live = None
            return 1
        if name == "qmi_client_send_raw_msg_sync" and self.case == "transport":
            assert (a - 1000, b) == RAW[0] and not d
            self.requests.append(RAW[0])
            return -3
        return super().dispatch(name, a, b, c, d, p)


class Stock15(Stock13, Phone15):
    variant = "Calls"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == CNG:
            return Phone15.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)


class CallTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertFalse(t.live or t.hash or t.provider)
        self.assertLessEqual(t.wait, 7150)
        self.assertNotIn("RIL_GetIMSStatus", t.resolved)
        for s in (
            "PRIVATE",
            "305419896",
            "123456789",
            "ba6558c9",
            "7b6fb1f9",
            "f5eac914",
        ):
            self.assertNotIn(s, t.msg + log + "".join(t.debug))
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        if isinstance(t, Stock15):
            self.assertEqual([(s, m) for s, m, _ in t.frames], RAW)
        else:
            self.assertEqual(
                t.requests,
                [] if t.case in {"denied", "export", "empty", "no-open"} else RAW,
            )
        return t.msg

    def test_idle(self):
        t = Phone15("rm892")
        self.assertEqual(
            self.check(t).splitlines(),
            [line.replace(" same", " diff") for line in SCREEN],
        )
        self.assertEqual(t.files, list(NAMES))
        self.assertEqual(len(t.calls), 2)
        self.check(Phone15(app=False))

    def test_absence(self):
        t = Phone15()
        t.direct = [OK]
        t.replies[1] = (1, windows((5, 7)))
        msg = self.check(t)
        self.assertIn("MF 0  USIM 1  ISIM 1", msg)
        self.assertIn("Calls ?   Talk ?", msg)
        self.assertIn("2F OK", msg)
        t = Phone15()
        t.replies[1] = (1, windows((0, 5)))
        self.assertIn("MF ?  USIM 1  ISIM ?", self.check(t))

    def test_same_record(self):
        for rows, expected in [
            ([row()], (1, 1, 1, 1, 1)),
            ([row(0)], (1, 0, 1, 0, 0)),
            ([row(2, 7)], (1, 1, 0, 0, 0)),
            ([row(2, 7), row(0, key=2)], (2, 1, 1, 0, 0)),
            ([row(2, 4, 6), row(0, 2, key=2)], (1, 1, 1, 1, 0)),
            ([row(2, 4, 5)], (0, 1, 1, 1, 0)),
            ([row(3), row(11, key=2)], (2, 0, 2, 0, 0)),
            ([row(key=i + 1) for i in range(7)], (7, 7, 7, 7, 7)),
        ]:
            t = Phone15()
            t.direct = [tlv(17, b"PRIVATE123456789") + calls(*rows)]
            talk, ip, lte, both, connected = expected
            self.assertIn(
                f"Calls {len(rows)}   Talk {talk}\nIP {ip}   LTE {lte}\nIP+LTE {both}   Talk {connected}",
                self.check(t),
            )

    def test_unusable(self):
        for data in [
            calls(row())[:-1],
            OK + OK,
            OK + tlv(16, b""),
            OK + tlv(16, b"\0\0"),
            calls() + tlv(16, b"\0"),
            calls(row(), row()),
            calls(row(mode=8)),
            calls(row(kind=99)),
            calls(row(state=0)),
            calls(row()[:-1] + b"\2"),
            calls(*(row(key=i + 1) for i in range(8))),
            calls(row()) + b"X",
            tlv(2, word(1)),
        ]:
            t = Phone15()
            t.direct = [data]
            self.assertIn("2F bad\nCalls ?   Talk ?", self.check(t, 1))
            self.assertIn("IP+LTE ?   Talk ?", t.msg)
        t = Phone15()
        t.direct = [error(16) + tlv(16, b"\1" + row())]
        self.assertIn("2F Q16\nCalls ?", self.check(t, 1))

    def test_independence(self):
        for case, text, rc in [
            ("no-cng", "WMRil W5", 1),
            ("no-hash", "Proxy W127", 1),
            ("read-failed", "Proxy W5", 1),
            ("hash-err", "QCCI HC0000001", 1),
            ("access", "WMRil W5\nQCCI diff", 1),
            ("missing", "RIL W5", 1),
            ("blocked", "RIL W5", 1),
            ("init", "RIL H80070005", 1),
            ("retry", "Card OK", 0),
            ("stray", "Card OK", 0),
            ("inline", "Card OK", 0),
            ("submit", "Card S80070005", 1),
            ("timeout", "Card timeout", 1),
            ("transport", "2F T-3", 1),
            ("oversize", "2F bad", 1),
            ("denied", "VOICE -", 10),
            ("export", "VOICE -", 11),
            ("empty", "VOICE -", 1),
            ("no-open", "VOICE -", 1),
            ("release-failed", "Exit 1", 1),
            ("no-file", "Exit 15", 15),
        ]:
            with self.subTest(case=case):
                self.assertIn(text, self.check(Phone15(case), rc))
        t = Phone15()
        t.images[NAMES[0]] = b""
        self.assertIn("WMRil W38", self.check(t, 1))

    @unittest.skipUnless(
        all(DLL.with_name(s).is_file() for s in NAMES), "Prepare 925 SG files"
    )
    def test_factory(self):
        idle = Phone15("rm892")
        idle.images = {s: DLL.with_name(s).read_bytes() for s in NAMES}
        self.assertEqual(self.check(idle).splitlines(), SCREEN)

        for changed in (False, True):
            t = Stock15("reply")
            t.images = {s: DLL.with_name(s).read_bytes() for s in NAMES}
            if changed:
                data = t.images[NAMES[0]]
                t.images[NAMES[0]] = data[:-1] + bytes([data[-1] ^ 1])
            t.direct = [calls(row())]
            self.assertIn(
                "WMRil " + ("diff" if changed else "same") + "\nQCCI same\nProxy same",
                self.check(t),
            )
            self.assertIn("IP+LTE 1   Talk 1", t.msg)
