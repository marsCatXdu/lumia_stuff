"""Exercise the nine focused reads against simulated endpoints on ARM."""

import struct
import unittest

from test_arm import Phone, response, tlv, word
from test_stock import DLL, StockPhone

REQUESTS = [
    (3, 0x4D),
    (3, 0x24),
    (1, 0x22),
    (1, 0x85),
    (33, 0x20),
    (33, 0x21),
    (5, 0x48),
    (5, 0x4A),
    (5, 0x51),
]
OK = tlv(2, bytes(4))
INFO = tlv(0x11, b"\0\1")
REG = tlv(0x10, b"\1")


def error(n):
    return tlv(2, struct.pack("<HH", 1, n))


def status_response(sid, msg, request):
    assert not request
    if (sid, msg) == (3, 0x24):
        return tlv(1, bytes([1, 2, 1, 2, 1, 8])) + OK
    if (sid, msg) == (1, 0x85):
        return OK + tlv(0x10, b"ImS") + tlv(0x11, b"\2") + tlv(0x12, b"\1")
    if sid == 5:
        return (
            OK
            + {0x48: REG + INFO, 0x4A: tlv(0x10, b"\4"), 0x51: REG + tlv(0x11, b"\2")}[
                msg
            ]
        )
    return response(sid, msg)


def working_data(sid, msg):
    # Synthetic, minimal payloads consistent with the visible fields.
    # The unreported values and APN are arbitrary test data.
    return {
        (3, 0x4D): OK
        + tlv(0x14, b"\2\2\1")
        + tlv(0x21, b"\1")
        + tlv(0x29, b"\1")
        + tlv(0x2A, word(3)),
        (3, 0x24): OK + tlv(1, bytes([1, 1, 1, 2, 1, 8])),
        (1, 0x22): OK + tlv(1, b"\1\0"),
        (1, 0x85): OK + tlv(0x10, b"PRIVATE.APN") + tlv(0x11, b"\0") + tlv(0x12, b"\1"),
        (5, 0x48): error(52),
        (5, 0x4A): error(52),
        (5, 0x51): OK,
        (33, 0x20): error(3),
        (33, 0x21): error(3),
    }[sid, msg]


class StatusPhone(Phone):
    variant = "Status"

    def payload(self, sid, msg):
        if self.case == "working-data":
            return working_data(sid, msg)
        if self.case == "errors":
            return error(3)
        if self.case == "mixed":
            if sid == 33:
                return error(3)
            if (sid, msg) == (1, 0x22):
                return OK + tlv(1, b"\1\0")
            if (sid, msg) == (1, 0x85):
                return OK + tlv(0x10, b"PRIVATE.APN") + tlv(0x11, b"\0")
            if (sid, msg) == (3, 0x24):
                return status_response(sid, msg, b"") + tlv(0x12, b"PRIVATE-CELL")
            if (sid, msg) == (5, 0x51):
                return error(71) + REG
        if self.case == "absent" and sid == 5:
            return OK + (INFO if msg == 0x48 else b"")
        if self.case == "zero" and sid == 5:
            return OK + tlv(0x10, b"\0")
        if self.case == "invalid":
            if (sid, msg) == (5, 0x48):
                return OK + tlv(0x10, b"\1\0") + tlv(0x11, b"\0")
            if (sid, msg) == (5, 0x4A):
                return OK + REG + REG
            if (sid, msg) == (3, 0x24):
                return OK + tlv(1, bytes([1, 2, 1, 2, 1]))
            if (sid, msg) == (1, 0x85):
                return error(15) + tlv(0x10, b"ImS")
        return status_response(sid, msg, b"")

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_send_raw_msg_sync":
            sid = a - 1000
            assert (sid, b) in REQUESTS and c and d == 0
            assert p[1] == 16384 and p[3] == 2000
            self.requests.append((sid, b))
            if self.case == "timeout":
                return -3
            blob = self.payload(sid, b)
            self.u.mem_write(p[0], blob)
            self.put(p[2], len(blob))
            return 0
        rc = super().dispatch(name, a, b, c, d, p)
        if (
            name == "qmi_client_get_service_list"
            and self.case == "working-data"
            and self.get(a + 8) == 5
        ):
            self.put(b, 0x100101)  # WMS transport 1, instance 16
        return rc


class StockStatus(StockPhone):
    variant = "Status"
    respond = staticmethod(status_response)


class StatusTests(unittest.TestCase):
    def test_status_dialog(self):
        for case, exit_code, rows in [
            (
                "ok",
                0,
                [
                    "NAS OK/OK   Net 1",
                    "CS/PS 2/1   WDS OK/OK",
                    "Link 2   Attach=ims 1",
                    "IP 2   OTA 1",
                    "WMS 0.0 OK/OK/OK",
                    "SMS reg 1   Type/cap 0/1",
                    "WMS net 4   LTE pref 1",
                    "State 2   Voice 2/1",
                    "GETs 9/9",
                ],
            ),
            (
                "mixed",
                1,
                [
                    "CS/PS 2/1",
                    "Link 1   Attach=ims 0",
                    "IP 0   OTA ?",
                    "WMS 0.0 OK/OK/Q71",
                    "SMS reg 1   Type/cap 0/1",
                    "WMS net 4   LTE pref ?",
                    "IMSA 0.0 Q3/Q3",
                    "Reg ?   Voice ?/?",
                    "GETs 6/9",
                ],
            ),
            (
                "working-data",
                1,
                [
                    "LTE 2   V/I/D 1/1/3   SMS ?",
                    "NAS OK/OK   Net 1",
                    "CS/PS 1/1   WDS OK/OK",
                    "Link 1   Attach=ims 0",
                    "IP 0   OTA 1",
                    "WMS 1.16 Q52/Q52/OK",
                    "SMS reg ?   Type/cap ?/?",
                    "WMS net ?   LTE pref ?",
                    "IMSA 0.0 Q3/Q3",
                    "Reg ?   Voice ?/?",
                    "GETs 5/9   Exit 1",
                ],
            ),
            ("absent", 0, ["SMS reg ?   Type/cap 0/1", "WMS net ?   LTE pref ?"]),
            ("zero", 0, ["SMS reg 0   Type/cap ?/?", "WMS net 0   LTE pref 0"]),
            (
                "invalid",
                1,
                [
                    "SMS reg ?   Type/cap ?/?",
                    "WMS 0.0 OK/bad/OK",
                    "CS/PS ?/?",
                    "Attach=ims ?",
                ],
            ),
            ("no-imsa", 0, ["IMSA - -/-", "GETs 7/7"]),
            ("two-routes", 0, ["GETs 9/9"]),
            ("errors", 14, ["WMS 0.0 Q3/Q3/Q3", "GETs 0/9"]),
            ("release-failed", 1, ["Release -1", "GETs 2/2"]),
            ("timeout", 13, ["WMS 0.0 T-3/T-3/T-3", "GETs 0/0"]),
            ("empty", 12, ["Services 0/4"]),
            ("no-open", 13, ["Open -2"]),
            ("denied", 10, ["Windows error 5"]),
            ("no-file", 15, ["Log error 5"]),
        ]:
            with self.subTest(case=case):
                p = StatusPhone(case, True)
                log = p.execute()
                self.assertEqual(p.exit, exit_code)
                self.assertFalse(p.old_reads)
                self.assertEqual(len(p.dialogs), 1)
                self.assertNotIn("PRIVATE", log + p.msg)
                self.assertNotIn("ImS", log + p.msg)
                self.assertLessEqual(len(p.msg.splitlines()), 12)
                self.assertLessEqual(max(map(len, p.msg.splitlines())), 32)
                for row in rows:
                    self.assertIn(row, p.msg)
                if case in ("ok", "two-routes", "mixed", "working-data"):
                    self.assertEqual(p.requests, REQUESTS)
                    self.assertEqual(p.seen, [3, 1, 33, 5])
                    self.assertEqual(p.opens, [3, 1, 33, 5])
                    self.assertTrue(log.startswith("LumiaQmiProbe 0.4"))
                    self.assertIn("[end]", log)

    def test_standalone(self):
        p = StatusPhone("mixed")
        log = p.execute()
        self.assertEqual(p.requests, REQUESTS)
        self.assertIn("wms_registered=1", log)
        self.assertNotIn("PRIVATE", log)
        self.assertNotIn("sms_lte_preference=", log)

    @unittest.skipUnless(DLL.is_file(), "Prepare the RM-892 client first")
    def test_stock_frames(self):
        p = StockStatus("reply")
        log = p.execute()
        self.assertEqual([(sid, msg) for sid, msg, txn in p.frames], REQUESTS)
        self.assertEqual(p.waits, [2000] * 9)
        self.assertEqual(p.opens, p.released)
        self.assertEqual(p.exit, 0)
        self.assertIn("wms_registered=1", log)
        self.assertIn("SMS reg 1   Type/cap 0/1", p.msg)
