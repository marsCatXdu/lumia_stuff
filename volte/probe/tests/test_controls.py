"""Exercise the 0.5 control queries and ensure the app reports uncertainty."""

import unittest

from test_arm import SELECTOR, TTY, Phone, response, tlv, word
from test_status import OK, REG, error, status_response, working_data
from test_stock import DLL, StockPhone

# Every request has an empty body except the two VOICE selectors.
PLAN = [
    (3, 0x4D, b""),
    (3, 0x24, b""),
    (3, 0x73, b""),
    (9, 0x41, SELECTOR),
    (9, 0x41, TTY),
    (18, 0x29, b""),
    (18, 0x37, b""),
    (33, 0x20, b""),
    (33, 0x21, b""),
    (5, 0x5C, b""),
    (5, 0x48, b""),
    (5, 0x4A, b""),
    (5, 0x5C, b""),
]


def ready(n):
    return OK + tlv(0x11, word(n))


def success(sid, msg, request):
    if (sid, msg) == (5, 0x5C):
        # An unregistered event listener and a ready 3GPP SMS service.
        return OK + tlv(0x10, b"\0") + tlv(0x11, word(1))
    if sid == 5 or (sid, msg) == (3, 0x24):
        return status_response(sid, msg, request)
    if (sid, msg) == (18, 0x29):
        return OK
    return response(sid, msg, request)


class Controls(Phone):
    variant = "Controls"

    def payload(self, sid, msg, request):
        if self.case == "errors":
            return error(3)
        if self.case == "working-data":
            # Synthetic fields matching the observed 0.5 dialog. No device log.
            if (sid, msg) == (5, 0x5C) or request == TTY:
                return success(sid, msg, request)
            if (sid, msg) == (3, 0x73):
                return error(71)
            if sid == 9:
                return error(1)
            if sid == 18:
                return error(3 if msg == 0x29 else 213)
            return working_data(sid, msg)
        if (sid, msg) == (5, 0x5C):
            first = self.requests.count((sid, msg, request)) == 1
            if self.case == "transition":
                return ready(0 if first else 3)
            if self.case == "missing":
                return OK + REG if first else error(52) + tlv(0x11, word(1))
            if self.case == "reserved":
                return ready(4) if first else OK + tlv(0x11, b"\1")
            if self.case == "duplicate" and first:
                return ready(1) + tlv(0x11, word(2))
        return success(sid, msg, request)

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_send_raw_msg_sync":
            sid = a - 1000
            assert c and d <= 4 and p[1] == 16384 and p[3] == 2000
            req = bytes(self.u.mem_read(c, d))
            assert (sid, b, req) in PLAN
            self.requests.append((sid, b, req))
            if self.case == "timeout":
                return -3
            blob = self.payload(sid, b, req)
            self.u.mem_write(p[0], blob)
            self.put(p[2], len(blob))
            return 0
        rc = super().dispatch(name, a, b, c, d, p)
        if (
            name == "qmi_client_get_service_list"
            and self.case == "working-data"
            and self.get(a + 8) == 5
        ):
            self.put(b, 0x100101)
        return rc


class StockControls(StockPhone):
    variant = "Controls"
    respond = staticmethod(success)


class TestControls(unittest.TestCase):
    def test_dialog(self):
        for case, rc, rows in [
            (
                "ok",
                0,
                [
                    "NAS OK/OK/OK",
                    "RAT 8   V/S 1/1",
                    "Voice D/T OK/OK",
                    "Pref 3   T field 1",
                    "IMS 0.0 OK/OK  Flag 1",
                    "SMS reg 1  Type 0  Net 4",
                    "Ready OK/OK   1/1",
                    "GETs 13/13",
                ],
            ),
            (
                "working-data",
                1,
                [
                    "LTE 2   V/I/D 1/1/3",
                    "NAS OK/OK/Q71   Net/PS 1/1",
                    "RAT ?   V/S ?/?",
                    "Voice D/T Q1/OK",
                    "Pref ?   T field 1",
                    "IMS 0.0 Q3/Q213  Flag ?",
                    "WMS 1.16 Q52/Q52",
                    "Ready OK/OK   1/1",
                    "SMS reg ?  Type ?  Net ?",
                    "IMSA 0.0 Q3/Q3",
                    "Reg ?   Voice ?/?",
                    "GETs 5/13   Exit 1",
                ],
            ),
            ("transition", 0, ["Ready OK/OK   0/3"]),
            ("missing", 1, ["Ready OK/Q52   ?/?"]),
            ("reserved", 0, ["Ready OK/OK   ?/?"]),
            ("duplicate", 1, ["Ready bad/OK   ?/1", "GETs 12/12"]),
            ("timeout", 13, ["Ready T-3/T-3   ?/?", "GETs 0/0"]),
            ("errors", 14, ["Ready Q3/Q3   ?/?", "GETs 0/13"]),
            ("two-routes", 0, ["GETs 13/13"]),
            ("no-imsa", 0, ["IMSA - -/-", "GETs 11/11"]),
            ("release-failed", 1, ["Release -1", "GETs 3/3"]),
            ("empty", 12, ["Services 0/5"]),
            ("no-open", 13, ["Open -2"]),
            ("denied", 10, ["Windows error 5"]),
            ("no-file", 15, ["Log error 5"]),
        ]:
            with self.subTest(case=case):
                p = Controls(case, True)
                log = p.execute()
                self.assertEqual(p.exit, rc)
                self.assertEqual(len(p.dialogs), 1)
                self.assertLessEqual(len(p.msg.splitlines()), 13)
                self.assertLessEqual(max(map(len, p.msg.splitlines())), 32)
                self.assertNotIn("PRIVATE", log + p.msg)
                self.assertFalse(p.old_reads)
                for row in rows:
                    self.assertIn(row, p.msg)
                if case in (
                    "ok",
                    "working-data",
                    "two-routes",
                    "errors",
                    "transition",
                    "timeout",
                ):
                    self.assertEqual(p.requests, PLAN)
                    self.assertEqual(p.seen, [3, 9, 18, 33, 5])
                    self.assertEqual(p.opens, p.seen)
                    self.assertTrue(log.startswith("LumiaQmiProbe 0.5"))
                    self.assertIn("[end]", log)

    def test_standalone(self):
        p = Controls("transition")
        log = p.execute()
        self.assertEqual(p.requests, PLAN)
        self.assertIn("sms_ready_before=0", log)
        self.assertIn("sms_ready_after=3", log)
        self.assertNotIn("PRIVATE", log)
        self.assertNotIn("wds_", log)

    @unittest.skipUnless(DLL.is_file(), "Prepare RM-892 client first")
    def test_stock_frames(self):
        # StockPhone also checks each frame's flags, size and payload.
        p = StockControls("reply")
        log = p.execute()
        self.assertEqual(p.exit, 0)
        self.assertEqual([(s, m) for s, m, t in p.frames], [(s, m) for s, m, _ in PLAN])
        self.assertEqual(p.waits, [2000] * len(PLAN))
        self.assertEqual(p.opens, p.released)
        self.assertIn("Ready OK/OK   1/1", p.msg)
        self.assertIn("sms_ready_after=1", log)
