"""0.19 ARM app. All services, responses and indications are synthetic."""

import unittest

from test_arm import REGS, Phone, tlv, word
from test_status import OK, error
from test_stock import DLL, StockPhone
from test_watch import PORT, Watch
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP

Q3 = error(3)
REG = OK + tlv(16, b"\1") + tlv(18, word(2)) + tlv(19, b"PRIVATE")
VOICE = OK + tlv(17, word(2)) + tlv(20, word(1))
GETS = [(18, 0x26, b""), (33, 0x20, b""), (33, 0x21, b"")]
START = [(18, 0x2A, tlv(19, b"\1")), (33, 0x22, tlv(17, b"\1") + tlv(18, b"\1"))]
END = [(33, 0x22, tlv(17, b"\0") + tlv(18, b"\0")), (18, 0x2A, tlv(19, b"\0"))]
BASE = GETS + START + GETS
MODE = OK + tlv(0x12, b"PRIVATE") + tlv(0x13, b"\1")
ALL = [MODE, Q3, Q3, OK, OK, OK + tlv(19, b"\0"), REG, VOICE, OK, OK]


class Startup(Watch):
    variant = "Startup"

    def __init__(self, case="normal", app=True):
        assert app
        super().__init__(case)
        self.replies = [Q3] * 8
        self.sent = []
        self.pause = []
        self.cb = {}
        self.pending = []
        self.clients = {}
        self.raw = None

    def answer(self, sid, msg, data):
        req = sid, msg, data
        assert req in GETS + START + END
        self.sent.append(req)
        return self.replies[len(self.sent) - 1]

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_get_service_list":
            sid = self.get(a + 8)
            assert sid in (18, 33)
            rc = Phone.dispatch(self, name, a, b, c, d, p)
            self.put(b, 0x100101 if self.case == "qmux" else 0x100)
            self.put(b + 4, int(self.case == "wrong-node"))
            self.put(b + 8, PORT + sid)
            if self.case == "partial":
                self.put(d, 3)
            return rc
        if name == "qmi_client_init":
            sid = self.get(b + 8)
            assert (
                self.get(a) == 0x100
                and not self.get(a + 4)
                and self.get(a + 8) == PORT + sid
            )
            assert c and d and not p[0]
            if self.case == "no-open" and sid == 18:
                return -2
            self.cb[sid] = c, d
            self.opens.append(sid)
            self.put(p[1], 1000 + sid)
            return 0
        if name == "qmi_client_send_raw_msg_sync":
            assert p[1] == 16384 and p[3] == 1000 and c and d <= 8
            blob = self.answer(a - 1000, b, bytes(self.u.mem_read(c, d)))
            self.raw = p[0]
            if blob is None:
                return -3
            self.u.mem_write(p[0], blob)
            self.put(p[2], 16385 if self.case == "size" else len(blob))
            return 0
        if name == "Sleep" and a == 2000:
            self.pause.append(a)
            if self.pending:
                self.resume = self.u.reg_read(UC_ARM_REG_LR)
                self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) - 8)
                return self.deliver()
            return 0
        if name == "resume":
            if self.pending:
                return self.deliver()
            self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) + 8)
            self.u.reg_write(UC_ARM_REG_LR, self.resume)
            return 0
        return Phone.dispatch(self, name, a, b, c, d, p)

    def deliver(self):
        sid, indication = self.pending.pop(0)
        callback, ctx = self.cb[sid]
        self.put(self.u.reg_read(UC_ARM_REG_SP), ctx)
        self.u.reg_write(UC_ARM_REG_LR, self.trap("resume"))
        # Unmapped payload ensures the callback never reads even one byte.
        for r, val in zip(REGS[1:], (indication, 0x00002000, 512)):
            self.u.reg_write(r, val)
        self.u.reg_write(UC_ARM_REG_PC, callback)
        return 1000 + sid


class StockStartup(StockPhone, Startup):
    variant = "Startup"

    def transport(self, name, a, b, c, d, p):
        if name == "lookup" and p[0]:
            assert c in (18, 33) and d == 1
            self.put(p[0], 1)
            self.u.mem_write(p[1], word(0x100) + word(0) + word(PORT + c) + bytes(8))
            return 1
        if name == "addrlen":
            return 8
        if name == "open":
            assert self.get(p[0]) == 0 and self.get(p[0] + 4) == PORT + c
            self.opens.append(c)
            self.clients[c] = b
            return 1000 + c
        if name == "send":
            sid = a - 1000
            assert self.get(b) == 0 and self.get(b + 4) == PORT + sid
            self.client = self.clients[sid]
            # The base test transport uses a service ID as lookup key.
            b = 0x7001F8E0
            self.put(b, sid)
        return super().transport(name, a, b, c, d, p)

    def expected(self, sid, msg):
        return (BASE + END)[len(self.sent)][2]

    def respond(self, sid, msg, request):
        return self.answer(sid, msg, request)


class StartupTests(unittest.TestCase):
    def run_app(self, t, rc=0):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("notifications", t.dialogs[0])
        status = t.dialogs[1]
        self.assertLessEqual(len(status.splitlines()), 11)
        self.assertLessEqual(max(map(len, status.splitlines())), 30)
        self.assertNotIn("PRIVATE", status + log + "".join(t.debug))
        if t.raw:
            self.assertEqual(bytes(t.u.mem_read(t.raw, 16384)), bytes(16384))
        return status

    def test_rm892_instant_result(self):
        t = Startup()
        self.assertEqual(
            self.run_app(t).splitlines(),
            [
                "IPC IMS/A 0/0",
                "Pre 26 Q3  Test ?",
                "20/21 Q3/Q3",
                "IMS 2A Q3  Off -",
                "IMSA 22 Q3  Off -",
                "Wait 0  Events 0/0/0",
                "Post 26 Q3  Test ?",
                "20/21 Q3/Q3",
                "Rel 0/0  Exit 0",
            ],
        )
        self.assertEqual(t.sent, BASE)
        self.assertEqual(t.pause, [])
        self.assertEqual(t.released, [18, 33])

    def test_accept(self):
        t = Startup()
        t.replies = ALL
        t.pending = [
            (18, 46),
            (18, 36),
            (33, 46),
            (33, 36),
            (33, 37),
            (33, 37),
            (33, 35),
        ]
        s = self.run_app(t)
        for line in (
            "Pre 26 OK  Test 1",
            "Post 26 OK  Test 0",
            "R 1/2  V 2/1",
            "Wait 2  Events 1/1/2",
            "IMSA 22 OK  Off OK",
        ):
            self.assertIn(line, s)
        self.assertEqual(t.sent, BASE + END)
        self.assertEqual(t.pause, [2000])

    def test_partial_subscription(self):
        for i in (0, 1):
            t = Startup()
            t.replies = [OK, REG, VOICE, Q3, Q3, Q3, Q3, Q3, OK]
            t.replies[3 + i] = OK
            s = self.run_app(t)
            self.assertIn("Pre 26 OK  Test ?", s)
            self.assertIn("R 1/2  V 2/1", s)
            self.assertEqual(t.sent, BASE + [END[1 - i]])
            self.assertEqual(t.pause, [2000])

    def test_invalid_or_incomplete_read(self):
        for reply in [
            None,
            OK + OK,
            OK + tlv(19, b"\2"),
            MODE + MODE[7:],
            tlv(2, b"\1\0\0\0"),
            OK + tlv(19, b"\0\0"),
            b"bad",
        ]:
            t = Startup()
            t.replies[0] = reply
            self.assertIn("Test ?", self.run_app(t, 1))
            self.assertEqual(t.sent, GETS)
        t = Startup("size")
        self.assertIn("Pre 26 bad", self.run_app(t, 1))
        self.assertEqual(t.sent, GETS)

    def test_cleanup(self):
        for i in (3, 4, 5, 6, 7, 8, 9):
            for bad in (None, OK + OK):
                t = Startup()
                t.replies = ALL.copy()
                t.replies[i] = bad
                self.run_app(t, 1)
                expected = (
                    BASE[:4] + END[1:]
                    if i == 3
                    else BASE[:5] + END
                    if i == 4
                    else BASE + END
                )
                self.assertEqual(t.sent, expected)
                self.assertEqual(t.released, [18, 33])
        t = Startup("release-failed")
        t.replies = ALL[:-2] + [Q3, OK]
        s = self.run_app(t, 1)
        self.assertIn("IMSA 22 OK  Off Q3", s)
        self.assertIn("Rel -1/-1", s)
        self.assertEqual(t.sent, BASE + END)

    def test_routing(self):
        for case in (
            "no-open",
            "no-imsa",
            "partial",
            "wrong-node",
            "same-family",
            "qmux",
        ):
            t = Startup(case)
            self.run_app(t, 1)
            self.assertEqual(t.sent, [])
            self.assertEqual(
                t.released, {"no-open": [33], "no-imsa": [18]}.get(case, [])
            )

    def test_no_start(self):
        for case in ("cancel", "back", "null", "stranger", "ui-error"):
            t = Startup(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(hasattr(t, "worker"))
            self.assertEqual(t.seen, [])

    @unittest.skipUnless(DLL.is_file(), "Prepare the 925 client in volte/inputs")
    def test_925_client(self):
        for replies, expected in [([Q3] * 8, BASE), (ALL, BASE + END)]:
            t = StockStartup("reply")
            t.replies = replies
            self.run_app(t)
            self.assertEqual(t.sent, expected)
            self.assertEqual(t.released, [18, 33])
            self.assertEqual(t.paths, [])
