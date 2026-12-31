"""0.6 on ARM with simulated clients, plus real 8960 QCCI in a closed VM."""

import struct
import unittest

from test_arm import REGS, Phone, response, tlv, word
from test_ril import S800, Radio
from test_status import OK, error
from test_stock import DLL, StockPhone
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

ON = tlv(0x10, b"\1") + tlv(0x11, b"\1")
OFF = tlv(0x10, b"\0") + tlv(0x11, b"\0")
NAS = (3, 0x4D, b"")
GETS = [(33, 0x20, b""), (33, 0x21, b"")]
START, END = (33, 0x22, ON), (33, 0x22, OFF)
SESSION = GETS + [START] + GETS + [END]
VOICE = tlv(0x11, word(2)) + tlv(0x14, word(1))
REG = tlv(1, b"\1") + tlv(0x12, b"PRIVATE")


class Events(Phone):
    variant = "Events"

    def __init__(self, case, app=True):
        super().__init__(case, app)
        self.waits = 0
        self.callbacks = []

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_init" and self.get(b + 8) == 33:
            assert c and d
            self.callbacks.append((c, d))
            return super().dispatch(name, a, b, 0, 0, p)
        if name == "Sleep" and a == 8000:
            self.waits += 1
            if self.case in (
                "two-routes",
                "short",
                "duplicate",
                "empty-event",
                "ignored",
                "range",
                "omit",
                "registration",
                "empty-service",
            ):
                indication = 0x24
                event = VOICE
                if self.case == "two-routes" and self.waits == 2:
                    indication, event = 0x23, REG
                if self.case == "short":
                    event = VOICE[:-1]
                if self.case == "duplicate":
                    event = VOICE + VOICE
                if self.case == "range":
                    event = tlv(0x11, word(0x100))
                if self.case == "omit":
                    event = tlv(0x11, word(0))
                if self.case == "ignored":
                    indication = 0x25
                if self.case == "empty-event":
                    indication, event = 0x23, b""
                if self.case == "empty-service":
                    event = b""
                if self.case == "registration":
                    indication, event = 0x23, tlv(1, b"\0")
                callback, context = self.callbacks[-1]
                addr = 0x7001F900
                if event:
                    self.u.mem_write(addr, event)
                # Replace Sleep by an invocation of the built callback. Keep
                # the caller's return address and restore its stack on return.
                sp = self.u.reg_read(UC_ARM_REG_SP)
                self.put(sp - 8, context)
                self.u.reg_write(UC_ARM_REG_SP, sp - 8)
                self.resume = self.u.reg_read(UC_ARM_REG_LR)
                self.u.reg_write(UC_ARM_REG_LR, self.trap("resume"))
                for r, val in zip(
                    REGS[1:], (indication, addr if event else 0, len(event))
                ):
                    self.u.reg_write(r, val)
                self.u.reg_write(UC_ARM_REG_PC, callback)
                return 1033
            return 0
        if name == "resume":
            self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) + 8)
            self.u.reg_write(UC_ARM_REG_LR, self.resume)
            return 0
        if name == "qmi_client_release" and a == 1033 and self.case == "close-error":
            self.released.append(33)
            return -1
        if name != "qmi_client_send_raw_msg_sync":
            return super().dispatch(name, a, b, c, d, p)
        sid = a - 1000
        assert c and d <= 8 and p[1] == 16384 and p[3] == 2000
        req = (sid, b, bytes(self.u.mem_read(c, d)))
        assert req in [NAS] + SESSION
        self.requests.append(req)
        if req == NAS:
            blob = response(sid, b)
        elif req == START:
            if self.case == "on-timeout":
                return -3
            blob = {"reject": error(3), "bad-on": b"\2", "unsupported": error(71)}.get(
                self.case, OK
            )
        elif req == END:
            blob = error(3) if self.case == "off-error" else OK
        elif self.case == "no-baseline":
            return -3
        elif self.case == "transition" and self.waits:
            blob = response(sid, b)
        else:
            blob = error(3)
        self.u.mem_write(p[0], blob)
        self.put(p[2], len(blob))
        return 0


class StockEvents(StockPhone):
    variant = "Events"

    def expected(self, sid, msg):
        if (sid, msg) == (33, 0x22):
            return END[2] if len(self.frames) == 6 else START[2]
        return b""

    @staticmethod
    def respond(sid, msg, req):
        if sid == 3:
            return response(sid, msg)
        return OK if msg == 0x22 else error(3)

    def dispatch(self, name, a, b, c, d, p):
        if name == "Sleep" and a == 8000:
            # Inject a complete incoming QMI indication, not a response,
            # at the same stock receive entry as the synchronous frames.
            frame = (
                struct.pack("<BHHH", 4, 1, self.indication, len(self.payload))
                + self.payload
            )
            ptr = 0x7001F900
            self.u.mem_write(ptr, frame)
            self.u.reg_write(REGS[1], ptr)
            self.u.reg_write(REGS[2], len(frame))
            self.u.reg_write(UC_ARM_REG_PC, self.base + 0x1661)
            return self.client
        return super().dispatch(name, a, b, c, d, p)


class EventTests(unittest.TestCase):
    def test_rm892_06_screen(self):
        # Reconstruct the two rejections in the 0.6 handset screenshot.
        # The ordinary "two-routes" case supplies the two endpoint records.
        class DualReject(Events):
            def dispatch(self, name, a, b, c, d, p):
                if name == "qmi_client_get_service_list" and self.get(a + 8) == 33:
                    self.case = "two-routes"
                    rc = super().dispatch(name, a, b, c, d, p)
                    self.case = "reject"
                    return rc
                result = super().dispatch(name, a, b, c, d, p)
                if name == "qmi_client_send_raw_msg_sync" and a == 1003:
                    data = bytes(self.u.mem_read(p[0], self.get(p[2])))
                    self.u.mem_write(
                        p[0], data.replace(tlv(0x2A, word(1)), tlv(0x2A, word(3)))
                    )
                return result

        p = DualReject("reject")
        p.execute()
        self.assertEqual(p.waits, 0)
        self.assertEqual(p.requests, [NAS] + (GETS + [START]) * 2)
        self.assertEqual(p.released, [3, 33, 33])
        lines = ["LTE 2   V/I/D 1/1/3"]
        for route in ("0.0", "1.16"):
            lines.extend(
                [
                    f"IMSA {route}  On Q3  Off -",
                    "Pre Q3/Q3  R? V?/?",
                    "Post -/-  R? V?/?",
                    "Events R/S 0/0  Bad 0",
                    "Last  R? V?/?",
                ]
            )
        self.assertEqual(p.msg.splitlines(), lines + ["Exit 1  Release 0"])
        self.assertEqual(p.exit, 1)

    def test_sessions(self):
        for case, plan, waits, rows in [
            (
                "two-routes",
                SESSION * 2,
                2,
                [
                    "IMSA 0.0  On OK  Off OK",
                    "IMSA 1.16  On OK  Off OK",
                    "Events R/S 0/1  Bad 0\nLast  R? V2/1",
                    "Events R/S 1/0  Bad 0\nLast  R1 V?/?",
                ],
            ),
            ("quiet", SESSION, 1, ["Events R/S 0/0  Bad 0", "Last  R? V?/?"]),
            ("transition", SESSION, 1, ["Pre Q3/Q3  R? V?/?", "Post OK/OK  S2 V2/1"]),
            ("reject", GETS + [START], 0, ["On Q3  Off -", "Post -/-  R? V?/?"]),
            ("unsupported", GETS + [START], 0, ["On Q71  Off -"]),
            ("on-timeout", GETS + [START, END], 0, ["On T-3  Off OK"]),
            ("bad-on", GETS + [START, END], 0, ["On bad  Off OK"]),
            ("off-error", SESSION, 1, ["On OK  Off Q3"]),
            ("no-baseline", GETS, 0, ["On -  Off -", "Pre T-3/T-3"]),
            ("close-error", SESSION, 1, ["Release -1"]),
            ("no-imsa", [], 0, ["IMSA lookup -2", "Exit 1"]),
        ]:
            with self.subTest(case=case):
                p = Events(case)
                log = p.execute()
                self.assertEqual(p.requests, [NAS] + plan)
                self.assertEqual(p.waits, waits)
                self.assertEqual(len(p.dialogs), 1)
                self.assertLessEqual(len(p.msg.splitlines()), 12)
                self.assertLessEqual(max(map(len, p.msg.splitlines())), 32)
                self.assertFalse(p.old_reads)
                self.assertNotIn("PRIVATE", log + p.msg)
                self.assertIn("LumiaQmiProbe 0.6", log)
                self.assertIn("[end]", log)
                for row in rows:
                    self.assertIn(row, p.msg)
                if case == "two-routes":
                    self.assertNotEqual(p.callbacks[0][1], p.callbacks[1][1])

    @unittest.skipUnless(
        S800.is_file() and S800.with_name("WMRil.dll").is_file(),
        "Prepare RM-937 inputs",
    )
    def test_indication_layout(self):
        # Independently decode the request selectors and callback examples
        # with the 1520's Qualcomm client and IMSA service table.
        radio = Radio(S800)
        self.assertEqual(radio.decode(33, 0, 0x22, ON, 8), b"\1\1\1\1" + bytes(4))
        self.assertEqual(radio.decode(33, 0, 0x22, OFF, 8), b"\1\0\1\0" + bytes(4))
        self.assertEqual(
            radio.decode(33, 2, 0x23, tlv(1, b"\1"), 12), b"\1" + bytes(11)
        )
        fields = radio.decode(33, 2, 0x24, VOICE, 80)
        self.assertEqual(struct.unpack_from("<II", fields, 8), (1, 2))
        self.assertEqual(struct.unpack_from("<II", fields, 32), (1, 1))

    def test_event_validation(self):
        for case, counts, last in [
            ("short", "0/0  Bad 1", "R? V?/?"),
            ("duplicate", "0/0  Bad 1", "R? V?/?"),
            ("range", "0/0  Bad 1", "R? V?/?"),
            ("empty-event", "0/0  Bad 1", "R? V?/?"),
            ("empty-service", "0/1  Bad 0", "R? V?/?"),
            ("ignored", "0/0  Bad 0", "R? V?/?"),
            ("registration", "1/0  Bad 0", "R0 V?/?"),
            ("omit", "0/1  Bad 0", "R? V0/?"),
        ]:
            with self.subTest(case=case):
                p = Events(case)
                p.execute()
                self.assertIn("Events R/S " + counts + "\nLast  " + last, p.msg)

    def test_standalone(self):
        p = Events("quiet", False)
        log = p.execute()
        self.assertEqual(p.requests, [NAS] + SESSION)
        self.assertIn("indications_enable=1", log)
        self.assertIn("indications_enable=0", log)
        self.assertIn("registration_events=0", log)

    @unittest.skipUnless(DLL.is_file(), "Prepare RM-892 client")
    def test_stock_receive(self):
        for mid, payload, expected in [
            (0x23, REG, "Last  R1 V?/?"),
            (0x24, VOICE, "Last  R? V2/1"),
        ]:
            with self.subTest(mid=mid):
                p = StockEvents("reply")
                p.indication, p.payload = mid, payload
                log = p.execute()
                self.assertEqual(
                    [(s, m) for s, m, t in p.frames],
                    [(s, m) for s, m, _ in [NAS] + SESSION],
                )
                self.assertIn("On OK  Off OK", p.msg)
                self.assertIn(expected, p.msg)
                self.assertEqual(p.opens, [3, 33])
                self.assertEqual(p.released, p.opens)
                self.assertNotIn("PRIVATE", log + p.msg)
