"""Execute 0.13's ARM code with synthetic callbacks and fixed raw reads."""

import struct
import unittest

from test_arm import REGS, Phone, tlv, word
from test_stock import DLL, StockPhone
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

PROXY = 0x4321
RADIO = 0x6789
EQUIPMENT = "RIL_GetEquipmentState"
DM = "RIL_GetDMProfileConfigInfo"
STATUS = "RIL_GetIMSStatus"
GETS = [(EQUIPMENT, 0), (DM, 25), (DM, 1), (DM, 4), (STATUS, 0)]
RAW = [(18, 0x25), (18, 0x27), (18, 0x37), (5, 0x48)]
OK = tlv(2, bytes(4))


def error(hr):
    return 2, word(16) + word(1) + word(hr) + word(0xABCDE123)


def dm_value(flag):
    return 1, word(528) + word(1) + word(flag) + b"PRIVATE".ljust(516, b"x")


def ims(n=24, mask=3, valid=4):
    return 1, word(n) + word(valid) + word(0) + word(0x12345678) + word(mask) + word(
        0
    ) + bytes(n - 24)


class Phone13(Phone):
    gets = GETS
    raw = RAW
    settings = DM
    variant = "Radio"

    def __init__(self, case="ok", app=True):
        super().__init__(case, app)
        self.replies = [(1, word(4)), dm_value(1), dm_value(0), dm_value(0), ims()]
        self.direct = [OK, OK, OK + tlv(0x13, b"\1"), OK + tlv(0x10, b"\0")]
        self.calls = []
        self.pending = []
        self.closed = 0
        self.wait = 0
        self.attempts = 0
        self.resolved = []

    def deliver(self, ctx, code, data, handle=RADIO, cookie=None):
        ptr = 0x7001D000
        if data:
            self.u.mem_write(ptr, data)
        sp = self.u.reg_read(UC_ARM_REG_SP)
        self.put(sp - 8, len(data))
        self.put(sp - 4, self.cookie if cookie is None else cookie)
        self.u.reg_write(UC_ARM_REG_SP, sp - 8)
        self.resume = self.u.reg_read(UC_ARM_REG_LR)
        self.u.reg_write(UC_ARM_REG_LR, self.trap("resume"))
        for r, v in zip(REGS[1:], (code, ctx, ptr if data else 0)):
            self.u.reg_write(r, v)
        self.u.reg_write(UC_ARM_REG_PC, self.callback)
        return handle

    def dispatch(self, name, a, b, c, d, p):
        if (
            name == "LoadLibraryExW"
            and self.string(a) == r"C:\Windows\System32\rilProxy.dll"
        ):
            assert b == c == 0
            return 0 if self.case == "blocked" else PROXY
        if name == "GetProcAddress" and a == PROXY:
            fn = self.string(b, False)
            assert fn in {
                EQUIPMENT,
                self.settings,
                STATUS,
                "RIL_Initialize",
                "RIL_Deinitialize",
            }
            self.resolved.append(fn)
            return (
                0
                if self.case == "missing" and fn == self.gets[-1][0]
                else self.trap(fn)
            )
        if name == "RIL_Initialize":
            assert a == 1 and b and c and not d and p[0] == 0 and p[1]
            assert self.string(p[2]) == "LumiaQmiProbe"
            self.callback = b
            self.cookie = p[1]
            if self.case == "init":
                return 0x80070005
            self.put(p[3], RADIO if self.case != "null" else 0)
            return 0
        if name == "RIL_Deinitialize":
            assert a == RADIO
            self.closed += 1
            return 0x80004005 if self.case == "close" else 0
        if name in (EQUIPMENT, self.settings, STATUS):
            assert a == RADIO and b and not self.closed
            if name != EQUIPMENT:
                assert c == 0
            self.attempts += 1
            if self.case in ("retry", "absent") and (
                self.attempts == 1 or self.case == "absent"
            ):
                assert name == EQUIPMENT
                return 0x81000050
            i = len(self.calls)
            assert b not in self.calls and self.gets[i] == (
                name,
                d if name == DM else 0,
            )
            self.calls.append(b)
            if self.case == "submit" and i == 1:
                return 0x80070005
            if self.case == "unavailable" and i == 1:
                return 0x81000005
            if self.case == "timeout" and i == 1:
                return 0
            if self.case == "stray" and i == 1:
                self.pending.extend(
                    [
                        (0xBAADF00D, *dm_value(0)),
                        (self.calls[0], *dm_value(0)),
                        (b, *dm_value(0), RADIO + 1),
                        (b, *dm_value(0), RADIO, 42),
                    ]
                )
            if self.case == "inline":
                return self.deliver(b, *self.replies[i])
            self.pending.append((b, *self.replies[i]))
            return 0
        if name == "Sleep":
            self.wait += a
            assert a in (25, 400, 750)
            if self.pending and a == 25:
                return self.deliver(*self.pending.pop(0))
            return 0
        if name == "resume":
            self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) + 8)
            self.u.reg_write(UC_ARM_REG_LR, self.resume)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            i = len(self.requests)
            assert (
                (a - 1000, b) == self.raw[i]
                and c
                and d == 0
                and p[1] == 16384
                and p[3] == 2000
            )
            self.requests.append((a - 1000, b))
            if self.case == "transport" and i == 1:
                return -3
            blob = self.direct[i]
            self.u.mem_write(p[0], blob)
            self.put(p[2], len(blob) if self.case != "oversize" else 16385)
            return 0
        rc = super().dispatch(name, a, b, c, d, p)
        if (
            name == "qmi_client_get_service_list"
            and self.case == "rm892"
            and self.get(a + 8) in (5, 9, 11)
        ):
            self.put(b, 0x100101)
        return rc


class Stock13(StockPhone, Phone13):
    variant = "Radio"

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == PROXY:
            return Phone13.dispatch(self, name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        assert (sid, msg) == self.raw[len(self.frames)]
        return b""

    def respond(self, sid, msg, request):
        return self.direct[len(self.frames) - 1]


class RadioTests(unittest.TestCase):
    def check(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(
            t.closed, int(t.case not in ("blocked", "init", "missing", "null"))
        )
        self.assertLessEqual(t.wait, 7150)
        if t.case == "no-file":
            self.assertEqual(log, "")
            self.assertIn("[end]", "".join(t.debug))
        else:
            self.assertIn("[end]", log)
        for text in ("PRIVATE", "305419896", "2882396451", "-1412570845"):
            self.assertNotIn(text, log + t.msg + "".join(t.debug))
        if t.app:
            self.assertEqual(len(t.dialogs), 1)
            self.assertEqual(len(t.msg.splitlines()), 11)
            self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        if isinstance(t, Stock13):
            self.assertEqual([(s, m) for s, m, _ in t.frames], RAW)
        else:
            self.assertEqual(
                t.requests,
                [] if t.case in ("denied", "export", "empty", "no-open") else RAW,
            )
        return t.msg

    def test_screen(self):
        t = Phone13()
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "RIL open OK   Exit 0",
                "Radio OK",
                "Voice 25 OK",
                "SIP 1 OK",
                "SMS 4 OK",
                "IMS status OK",
                "Switch 1   Mask 3",
                "QMI IMS 0.0  Flag 1",
                "25/27/37 OK/OK/OK",
                "WMS 0.0  48 OK",
                "Close OK   Rel 0/0",
            ],
        )
        self.assertEqual(len(t.calls), 5)
        self.check(Phone13(app=False))

    def test_rejections(self):
        t = Phone13()
        t.replies[1:] = [
            error(0x81000005),
            error(0x81000001),
            error(0x81000001),
            error(0x81000047),
        ]
        t.direct = [tlv(2, struct.pack("<HH", 1, code)) for code in (3, 3, 213, 52)]
        msg = self.check(t, 1)
        for part in (
            "Voice 25 E81000005",
            "SIP 1 E81000001",
            "SMS 4 E81000001",
            "IMS status E81000047",
            "Switch ?   Mask ?",
            "25/27/37 Q3/Q3/Q213",
            "48 Q52",
        ):
            self.assertIn(part, msg)

    def test_rm892_screen(self):
        t = Phone13("rm892")
        t.replies[1:] = [
            error(0x81000005),
            error(0x81000001),
            error(0x81000001),
            error(0x80004005),
        ]
        t.direct = [tlv(2, struct.pack("<HH", 1, code)) for code in (3, 3, 213, 52)]
        self.assertEqual(
            self.check(t, 1).splitlines(),
            [
                "RIL open OK   Exit 1",
                "Radio OK",
                "Voice 25 E81000005",
                "SIP 1 E81000001",
                "SMS 4 E81000001",
                "IMS status E80004005",
                "Switch ?   Mask ?",
                "QMI IMS 0.0  Flag ?",
                "25/27/37 Q3/Q3/Q213",
                "WMS 1.16  48 Q52",
                "Close OK   Rel 0/0",
            ],
        )

    def test_callbacks(self):
        for case in ("retry", "inline", "stray", "multiple"):
            with self.subTest(case=case):
                t = Phone13(case)
                self.assertIn("Switch 1   Mask 3", self.check(t))
                self.assertEqual(t.attempts, 6 if case == "retry" else 5)
        for n in (24, 536, 540):
            t = Phone13()
            t.replies[4] = ims(n, 0)
            t.replies[1] = dm_value(0)
            self.assertIn("Switch 0   Mask 0", self.check(t))
        t = Phone13()
        t.replies[4] = ims(valid=0)
        self.assertIn("Mask ?", self.check(t))

    def test_separate_switch_fields(self):
        for flag in (0, 1):
            t = Phone13()
            t.replies[1] = dm_value(1 - flag)
            t.direct[2] = OK + tlv(0x12, bytes([1 - flag])) + tlv(0x13, bytes([flag]))
            self.assertIn(f"Flag {flag}", self.check(t))
            self.assertIn(f"Switch {1 - flag}", t.msg)

    def test_boundaries(self):
        for case, count, detail, rc in [
            ("blocked", 0, "open W5", 1),
            ("missing", 0, "open W5", 1),
            ("null", 0, "open bad", 1),
            ("init", 0, "open H80070005", 1),
            ("absent", 0, "Radio S81000050", 1),
            ("submit", 2, "Voice 25 S80070005", 1),
            ("unavailable", 5, "Voice 25 S81000005", 1),
            ("timeout", 2, "Voice 25 timeout", 1),
            ("close", 5, "Close H80004005", 1),
            ("denied", 5, "QMI IMS -", 10),
            ("export", 5, "QMI IMS -", 11),
            ("no-open", 5, "QMI IMS -", 1),
            ("empty", 5, "-/-/-", 1),
            ("release-failed", 5, "Rel -1/-1", 1),
            ("transport", 5, "OK/T-3/OK", 1),
            ("oversize", 5, "bad/bad/bad", 1),
            ("no-file", 5, "Exit 15", 15),
        ]:
            with self.subTest(case=case):
                t = Phone13(case)
                self.assertIn(detail, self.check(t, rc))
                self.assertEqual(len(t.calls), count)

    def test_bad(self):
        for bad in [
            (1, b""),
            (2, word(4)),
            (7, bytes(16)),
            (1, word(52) + bytes(524)),
            (1, word(528) + word(2) + bytes(520)),
            dm_value(2),
        ]:
            t = Phone13()
            t.replies[1] = bad
            self.assertIn("Switch ?", self.check(t, 1))
            self.assertIn("Voice 25 bad", t.msg)
        for bad in [
            OK + OK,
            OK + b"\x01",
            OK + tlv(0x13, b"\2"),
            OK + tlv(0x13, b"\0") * 2,
            tlv(2, word(1)),
            tlv(0x13, b"\1"),
            OK + tlv(0x13, b"\1")[:-1],
        ]:
            t = Phone13()
            t.direct[2] = bad
            self.assertIn("Flag ?", self.check(t, 1))
            self.assertIn("OK/OK/bad", t.msg)

    @unittest.skipUnless(DLL.is_file(), "Prepare pinned 925 QCCI")
    def test_stock(self):
        self.check(Stock13("reply"))
