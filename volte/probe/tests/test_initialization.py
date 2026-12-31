"""Run the original radio initializers with synthetic typed QMI replies.

The RM-937 guest executes its synchronous send wrapper. Stub the QCCI
boundary, timeout and client lookup. No transport or real client is used.
"""

import struct
import unittest

from test_arm import REGS, tlv, word
from test_ril import APP, CLIENT, DRIVER, S4, S800, SERVICE, Radio
from test_startup import START
from test_status import OK, error
from test_wms import call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP


class Initializer(Radio):
    def launch(self, settings, mode):
        self.reset(None)
        self.mode = mode
        self.sid = 18 if settings else 33
        u = self.cpu
        if not self.s4:
            u.mem_write(self.base + 0x26B480, word(0))
            u.mem_write(CLIENT + 0xC, word(self.sid) + word(123) + word(0))
            for off in [0x10004C, 0x88280, 0x13729C, 0x9B3B8]:
                u.hook_add(
                    UC_HOOK_CODE,
                    self.intercept,
                    begin=self.base + off,
                    end=self.base + off,
                )
        return call(
            u,
            self.base + (0xA4FF0 if self.s4 else (0xD7460 if settings else 0xD6300)),
            [SERVICE if settings else APP],
        )

    def intercept(self, u, pc, sz, x):
        off = pc - self.base
        a, b, c, d = [u.reg_read(r) for r in REGS]
        ret = 0
        if off == 0x1005D8:
            # Execute the wrapper instead of test_ril's early success stub.
            return
        elif off == 0x10004C:
            u.mem_write(b, word(DRIVER))
            ret = b
        elif off == 0x88280:
            ret = 2000
        elif off == 0x13729C:  # qmi_client_send_msg_sync thunk
            dst, n, ms = struct.unpack("<3I", u.mem_read(u.reg_read(UC_ARM_REG_SP), 12))
            assert a == 123 and n == 8 and b in (34, 42) and ms == 2000
            self.calls.append(("sync", b, bytes(u.mem_read(c, d))))
            if self.mode == "transport":
                ret = 0xFFFFFFFD
            else:
                u.mem_write(
                    dst,
                    self.decode(
                        self.sid, 1, b, error(3) if self.mode == "q3" else OK, n
                    ),
                )
        elif off == 0x9B3B8:
            ret = 0
        else:
            super().intercept(u, pc, sz, x)
            if off in (0xC5E6C, 0xA82D4) and self.mode == "no-client":
                u.reg_write(UC_ARM_REG_R0, 0)
            return
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


class InitializationTests(unittest.TestCase):
    @unittest.skipUnless(
        S4.is_file() and S4.with_name("WMRil.dll").is_file(), "Prepare RM-892 inputs"
    )
    def test_925(self):
        q = Initializer(S4)
        for mode, rc in [("ok", 1), ("no-client", 0)]:
            self.assertEqual(q.launch(True, mode), rc)
            self.assertEqual(q.calls, ["open"])
        # The 925 settings table can decode the 1520 notification request.
        self.assertEqual(
            q.decode(18, 0, 0x2A, START[0][2], 32), bytes(6) + b"\1\1" + bytes(24)
        )
        for value in (0, 1):
            blob = q.decode(18, 1, 0x26, OK + tlv(0x13, bytes([value])), 280)
            self.assertEqual(blob[277:279], bytes([1, value]))

    @unittest.skipUnless(
        S800.is_file() and S800.with_name("WMRil.dll").is_file(),
        "Prepare RM-937 inputs",
    )
    def test_1520_transport_and_qmi_results(self):
        q = Initializer(S800)
        for settings, (sid, msg, data) in zip((True, False), START):
            handlers = (
                [("subscribe", 8, 0x2E)]
                if settings
                else [("subscribe", 9, 0x24), ("subscribe", 9, 0x25)]
            )
            for mode, rc in [("ok", 1), ("q3", 1), ("transport", 0), ("no-client", 0)]:
                with self.subTest(sid=sid, mode=mode):
                    self.assertEqual(q.launch(settings, mode), rc)
                    if mode == "no-client":
                        self.assertEqual(q.calls, ["open"])
                        continue
                    self.assertEqual(q.calls[:-1], ["open"] + handlers)
                    self.assertEqual(q.calls[-1][:2], ("sync", msg))
                    self.assertEqual(q.encode_settings(sid, msg, q.calls[-1][2]), data)
                    if mode == "q3":
                        self.assertEqual(
                            q.decode(sid, 1, msg, error(3), 8), word(1) + word(3)
                        )
