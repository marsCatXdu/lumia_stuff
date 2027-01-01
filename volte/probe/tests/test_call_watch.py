"""0.35 ARM handset UI and parser, with no phone, numbers or live calls."""

import struct
import unittest
from typing import ClassVar

from test_arm import REGS, Phone, tlv, word
from test_directory import Q_PATH
from test_ril import S4, Radio
from test_status import OK, error
from test_stock import DLL
from test_transport import Factory
from test_watch import Watch
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_SP


def row(state=3, kind=2, mode=4, direction=1, key=6, conference=0):
    return bytes((key, state, kind, direction, mode, conference, 0))


def snapshot(*rows, event=False, reason=None, key=6):
    body = bytes([len(rows)]) + b"".join(rows)
    packet = (b"" if event else OK) + tlv(1 if event else 16, body)
    if reason is not None:
        packet += tlv(20 if event else 24, struct.pack("<BBH", 1, key, reason))
    return packet


EMPTY = snapshot()
CALL = snapshot(row())
END = snapshot(row(9), reason=52)
PRIVATE = b"PRIVATE-NUMBER-OR-NAME"


class Input:
    variant = "CallWatch"
    budget = 15_000_000

    def setup(self, frames=(), unsolicited=()):
        self.polls = list(frames)
        self.events = list(unsolicited)
        self.ms = 0
        self.ready = False
        self.raw = None
        self.titles = []
        self.gap = 500

    def ui(self, name, a, b, c, d):
        if name == "MessageDialog.7":
            self.titles.append(self.string(c))
        if name == "Operation.8" and len(self.titles) == 2:
            assert [self.labels[x] for x in self.buttons[2:]] == ["Wait", "Results"]
            assert self.config[2:] == ["Dialog.10", "Dialog.12"]
            self.put(b, self.buttons[3])
            return 0
        if name == "WaitForSingleObject" and not self.ready:
            # Simulate one pending wait to exercise the intermediate dialog
            # after the framework test harness has run the worker.
            assert not b
            self.ready = True
            return 258
        return super().ui(name, a, b, c, d)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return (0x123ABCDE + self.ms) & 0xFFFFFFFF
        if name == "Sleep" and a != 33:
            assert a == 500
            self.ms += self.gap
            if self.events:
                return self.indicate(*self.events.pop(0))
            return 0
        return super().dispatch(name, a, b, c, d, p)


class Sim(Input, Watch):
    def __init__(self, frames=(), events=(), case="ok"):
        super().__init__(case)
        self.setup(frames, events)

    def dispatch(self, name, a, b, c, d, p):
        if name in ("LoadLibraryExW", "GetProcAddress"):
            return Phone.dispatch(self, name, a, b, c, d, p)
        if name == "qmi_client_get_service_list":
            assert self.get(a + 8) == 9
            Phone.dispatch(self, name, a, b, c, d, p)
            self.put(b, 0x100201 if self.case != "wrong" else 0x110201)
            if self.case == "partial":
                self.put(d, 9)
            return 0
        if name == "qmi_client_init":
            assert c and d and not p[0] and self.get(a) == 0x100201
            self.cb, self.ctx = c, d
            return Phone.dispatch(self, name, a, b, 0, 0, p)
        if name == "qmi_client_send_raw_msg_sync":
            assert a == 1009 and b == 47 and c and not d
            assert p[1] == 16384 and p[3] == 1000
            self.requests.append((a, b))
            self.raw = p[0]
            assert not any(self.u.mem_read(self.raw, 16384))
            packet = self.polls.pop(0) if self.polls else EMPTY
            if packet is None:
                return -3
            self.u.mem_write(p[0], packet)
            self.put(p[2], len(packet) if self.case != "length" else 16385)
            return 0
        if name == "qmi_client_release":
            return Phone.dispatch(self, name, a, b, c, d, p)
        if name == "resume":
            self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) + 8)
            self.u.reg_write(UC_ARM_REG_LR, self.resume)
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def indicate(self, msg, payload):
        sp = self.u.reg_read(UC_ARM_REG_SP) - 8
        self.u.reg_write(UC_ARM_REG_SP, sp)
        self.put(sp, self.ctx)
        self.resume = self.u.reg_read(UC_ARM_REG_LR)
        self.u.reg_write(UC_ARM_REG_LR, self.trap("resume"))
        addr = 0x7001F900
        if payload:
            self.u.mem_write(addr, payload)
        for reg, arg in zip(REGS[1:], [msg, addr if payload else 0, len(payload)]):
            self.u.reg_write(reg, arg)
        self.u.reg_write(UC_ARM_REG_PC, self.cb)
        return 1009 if self.case != "other-client" else 1010


class Original(Input, Factory):
    versions: ClassVar = {9: (2, 1)}

    def __init__(self):
        super().__init__()
        self.setup(
            [EMPTY, snapshot(row(5))],
            [
                (46, snapshot(row(1), event=True)),
                (46, snapshot(row(), event=True)),
                (46, snapshot(row(9), event=True, reason=52)),
            ],
        )

    def indicate(self, msg, payload):
        wire = struct.pack("<BHHH", 4, 1, msg, len(payload)) + payload
        addr = 0x7001F900
        self.u.mem_write(addr, wire)
        self.u.reg_write(REGS[1], addr)
        self.u.reg_write(REGS[2], len(wire))
        self.u.reg_write(UC_ARM_REG_PC, self.base + 0x1661)
        return self.client

    def expected(self, sid, msg):
        assert (sid, msg) == (9, 47)
        return b""

    def respond(self, sid, msg, req):
        return self.polls.pop(0) if self.polls else EMPTY


class CallWatchTests(unittest.TestCase):
    def check(self, t, code, ready=True):
        out = t.execute()
        self.assertEqual(t.exit, code, t.msg)
        self.assertIn("No dialing", t.dialogs[0])
        self.assertEqual("Ready - 45 seconds" in t.titles, ready, t.msg)
        self.assertEqual(t.titles[-1], "Lumia QMI Probe 0.35")
        screen = t.dialogs[-1]
        self.assertLessEqual(len(screen.splitlines()), 11)
        self.assertLessEqual(max(map(len, screen.splitlines())), 29)
        self.assertNotIn("PRIVATE", out + t.msg + "".join(t.debug))
        if t.raw:
            self.assertFalse(any(t.u.mem_read(t.raw, 16384)))
        return screen

    def test_conversation(self):
        s = self.check(
            Sim(
                [
                    EMPTY,
                    snapshot(row(4)),
                    snapshot(row(5)),
                    CALL + tlv(17, PRIVATE),
                    END,
                ]
            ),
            0,
        )
        self.assertIn("Setup 1  Alert 1", s)
        self.assertIn("Talk 1  End 1", s)
        self.assertIn("State/T/M 3/2/4", s)
        self.assertIn("IP+LTE 1  Talk 1", s)
        self.assertIn("Why 52", s)
        self.assertIn("Rel 0  Exit 0", s)

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_factory_incoming_events(self):
        t = Original()
        s = self.check(t, 0)
        self.assertEqual(t.links, [0])
        self.assertEqual([(sid, msg) for sid, msg, _ in t.frames], [(9, 47)] * 6)
        self.assertIn("Events 3  Bad 0", s)
        self.assertIn("Setup 1  Alert 1", s)
        self.assertIn("State/T/M 3/2/4", s)
        self.assertIn("Why 52", s)

    @unittest.skipUnless(S4.is_file(), "Prepare RM-892 radio")
    def test_factory_voice_arrays(self):
        r = Radio(S4)
        for ind, op, size, at, cause in [
            (False, 47, 7608, 16, 3420),
            (True, 46, 6560, 4, 2376),
        ]:
            body = row(9)
            data = r.decode(
                9, 1 + ind, op, snapshot(body, event=ind, reason=0x123), size
            )
            self.assertEqual(data[at : at + 28], struct.pack("<7I", *body))
            self.assertEqual(data[cause : cause + 8], word(6) + word(0x123))

    def test_does_not_combine_states(self):
        s = self.check(Sim([snapshot(row(1)), snapshot(row(3, 0, 3)), END]), 3)
        self.assertIn("GSM/UMTS voice", s)
        self.assertIn("State/T/M 3/0/3", s)
        self.assertIn("IP+LTE 1  Talk 0", s)
        for kind, mode in [(0, 4), (2, 3), (2, 7), (0, 0)]:
            screen = self.check(Sim([snapshot(row(3, kind, mode)), END]), 3)
            self.assertIn("IP+LTE 1  Talk 0", screen)

    def test_035_on_rm892(self):
        # A possible schedule giving the observed summary. Neither callback
        # times nor the intermediate state are recoverable from the screen.
        class Replay(Sim):
            def dispatch(self, name, a, b, c, d, p):
                if name == "Sleep" and a == 500:
                    self.gap = [505, 512, 510, 31422, 511, 521, 519][
                        len(self.requests) - 1
                    ]
                return super().dispatch(name, a, b, c, d, p)

        events = [(47, b""), (47, b"")] + [
            (46, snapshot(row(i, 0, 0), event=True, reason=145 if i == 9 else None))
            for i in (1, 8, 9)
        ]
        self.assertEqual(
            self.check(Replay([], events), 3).splitlines(),
            [
                "No talk observed",
                "First OK  Lists 8/8",
                "Events 3  Bad 0  Miss 0",
                "Setup 1  Alert 0",
                "Talk 0  End 1",
                "State/T/M 1/0/0",
                "IP+LTE 0  Talk 0",
                "G/U talk 0  Why 145",
                "ms 34500  Gap 31422",
                "Rel 0  Exit 3",
            ],
        )

    def test_early_failure(self):
        events = [
            (46, snapshot(row(1, 0, 0), event=True)),
            (46, snapshot(row(9, 0, 0), event=True, reason=0x123) + tlv(16, PRIVATE)),
        ]
        out = self.check(Sim([], events), 3)
        self.assertIn("No talk observed", out)
        self.assertIn("Why 291", out)
        self.assertIn("Events 2", out)
        for snap in [snapshot(row(9), reason=55, key=7), snapshot(row(9))]:
            self.assertIn("Why ?", self.check(Sim([snap]), 3))

    def test_ambiguous_or_unrelated(self):
        for frame in [
            snapshot(row(), row(key=4)),
            snapshot(row(direction=2)),
            snapshot(row(kind=9)),
            snapshot(row(conference=1)),
            snapshot(row(kind=3)),
        ]:
            t = Sim([frame])
            t.gap = 45000
            self.assertIn("Exit 5", self.check(t, 5))
        for frames in [
            [CALL, snapshot(row(9, key=4))],
            [CALL, snapshot(row(1, direction=2)), END],
        ]:
            self.assertIn("Ambiguous calls", self.check(Sim(frames), 5))

    def test_no_observation(self):
        t = Sim()
        s = self.check(t, 2)
        self.assertIn("No call observed", s)
        self.assertIn("Lists 90/90", s)
        self.assertIn("ms 45000  Gap 500", s)
        t = Sim([OK, EMPTY], [(46, b""), (46, b"\x01\x04"), (47, b"\x00")])
        t.gap = 18000
        self.assertIn("Bad 2  Miss 1", self.check(t, 2))
        self.assertEqual(t.ms, 54000)
        t = Sim([], [(46, snapshot(row(), event=True))], "other-client")
        t.gap = 23000
        self.assertIn("Gap 23000", self.check(t, 2))
        t = Sim([OK])
        t.gap = 45000
        self.assertIn("Miss 1", self.check(t, 1))

    def test_refusal(self):
        for case in ("back", "cancel", "ui-error", "stranger", "null"):
            t = Sim(case=case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.seen or t.opens or t.requests)
        for case, code in (
            ("denied", 10),
            ("export", 11),
            ("no-open", 1),
            ("wrong", 1),
            ("partial", 1),
        ):
            t = Sim(case=case)
            self.check(t, code, False)
            self.assertFalse(t.requests)

    def test_bad_data(self):
        for packet in (
            CALL + OK,
            CALL + tlv(16, b"\0"),
            CALL[:-1],
            error(3),
            snapshot(row(0)),
            snapshot(row(), row()),
            snapshot(row(mode=8)),
            snapshot(row(9)) + tlv(24, b"\1\1"),
            None,
        ):
            self.check(Sim([packet]), 1, False)
        self.check(Sim([CALL], case="length"), 1, False)
        self.check(Sim([END], case="release-failed"), 4)
