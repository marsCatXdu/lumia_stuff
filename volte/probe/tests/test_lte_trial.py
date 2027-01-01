"""0.36 ARM app. All contacts, dialogs, clocks, calls and QMI transport
endpoints are artificial. Nothing in this suite can access a handset."""

import struct
import unittest
import uuid
from typing import ClassVar

from test_arm import REGS, STACK, STOP, Phone, tlv, word
from test_call_watch import EMPTY, PRIVATE, row, snapshot
from test_directory import Q_PATH
from test_outgoing import CLIENT4, CLIENT8, S4, S800, Radio, codec
from test_status import OK, error
from test_stock import DLL
from test_transport import Factory
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

# This string is used only in the intercepted Windows picker test.
LOCAL = "8" + "0" * 7
TARGET = "+65" + LOCAL
DISPLAY = "+65 " + LOCAL[:4] + " " + LOCAL[4:]
BODY = (
    tlv(1, TARGET.encode())
    + tlv(16, b"\0")
    + tlv(22, word(6))
    + tlv(24, word(3) + word(0))
)
HANG = tlv(1, b"\x06")
ACCEPT = OK + tlv(16, b"\x06")
REJECT = error(14) + tlv(20, b"\x91\x00")
VOICE = (9, 47)
DIAL = (9, 32)
END = (9, 33)
NAS = (3, 36)
REQUESTS = {VOICE: b"", NAS: b"", DIAL: BODY, END: HANG}
INFO = "00000036-0000-0000-c000-000000000046"


def serving(reg=1, home=1, rat=8, mcc=525):
    return (
        OK
        + tlv(1, bytes((reg, 1, 1, 2, 1, rat)))
        + tlv(16, bytes([home]))
        + tlv(18, struct.pack("<HHB", mcc, 0, len(PRIVATE)) + PRIVATE)
    )


class Driver:
    variant = "LteTrial"
    expected_display = DISPLAY
    budget = 24_000_000
    frame_sizes = (7, 11, 43)

    def setup(self, case="normal"):
        self.case = case
        self.labels = {}
        self.buttons = []
        self.titles = []
        self.config = []
        self.closed = False
        self.pick = LOCAL
        self.expected_bodies = REQUESTS
        self.clock = 0
        self.reads = 0
        self.end_at = None
        self.trace = []
        self.raw = None
        self.dial_ptr = None
        self.pre = EMPTY
        self.serving = serving()
        self.response = ACCEPT
        self.end_response = ACCEPT
        self.rows = [
            snapshot(row(1)),
            snapshot(row(5)),
            snapshot(row()),
            snapshot(row(9), reason=145),
        ]
        self.after = EMPTY
        self.remote = []

    def iid(self, addr, key):
        assert bytes(self.u.mem_read(addr, 16)) == uuid.UUID(key).bytes_le

    def ui(self, name, a, b, c, d):
        def give(ptr, kind):
            self.put(ptr, self.obj(kind))
            return 0

        if (
            name == "RoGetActivationFactory"
            and self.string(a) == "Windows.ApplicationModel.Contacts.ContactPicker"
        ):
            self.iid(b, "00000035-0000-0000-c000-000000000046")
            if self.case == "no-picker":
                return -10
            return give(c, "PickerFactory")
        if name == "PickerFactory.6":
            return give(b, "Picker")
        if name == "Picker.0":
            self.iid(b, "b35011cf-5cef-4d24-aa0c-340c5208725d")
            return give(c, "Picker2")
        if name == "Picker2.6":
            return give(b, "Fields")
        if name == "Fields.13":
            assert b == 1
            self.field = True
            return 0
        if name == "Picker2.7":
            assert self.field
            return give(b, "PickOp")
        if name == "PickOp.0":
            self.iid(b, INFO)
            return give(c, "PickInfo")
        if name == "PickInfo.7":
            self.put(b, 2 if self.case == "picker-back" else 1)
            return 0
        if name == "PickOp.8":
            if self.case == "picker-null":
                self.put(b, 0)
                return 0
            return give(b, "Contact")
        if name == "Contact.0":
            self.iid(b, "f312f365-bb77-4c94-802d-8328cee40c08")
            return give(c, "Contact2")
        if name == "Contact2.10":
            return give(b, "Phones")
        if name == "Phones.7":
            self.put(b, {"two": 2, "none": 0}.get(self.case, 1))
            return 0
        if name == "Phones.6":
            assert b == 0
            return give(c, "ItemPhone")
        if name == "ItemPhone.0":
            self.iid(b, "467dab65-2712-4f52-b783-9ea8111c63cd")
            return give(c, "PhoneValue")
        if name == "PhoneValue.6":
            self.write_wide(0x7001C000, self.pick)
            self.put(b, 0x7001C000)
            return 0
        if name == "MessageDialog.7":
            self.titles.append(self.string(c))
            self.buttons = []
            self.config = []
        if name == "UICommand.6":
            self.put(c, self.obj("Command"))
            self.labels[self.get(c)] = self.string(b)
            return 0
        if name == "Dialog.8":
            return give(b, "Commands")
        if name == "Commands.13":
            self.buttons.append(b)
            return 0
        if name in ("Dialog.10", "Dialog.12"):
            assert b == 0
            self.config.append(name)
            return 0
        if name == "Dialog.15" and self.titles[-1].startswith("LTE test -"):
            assert [self.labels[x] for x in self.buttons] == ["End"]
            return -1 if self.case == "no-end" else give(b, "EndOp")
        if name == "EndOp.0":
            self.iid(b, INFO)
            return give(c, "EndInfo")
        if name == "EndInfo.7":
            self.put(b, int(self.closed or self.case == "too-early"))
            return 0
        if name == "EndInfo.9":
            self.closed = True
            return 0
        if name == "Info.7" and self.case == "back-confirm" and len(self.titles) == 2:
            self.put(b, 2)
            return 0
        if name == "Operation.8":
            first = len(self.titles) == 1
            assert [self.labels[x] for x in self.buttons] == [
                "Cancel",
                "Choose" if first else "Call",
            ]
            assert self.config == ["Dialog.10", "Dialog.12"]
            if not first:
                assert self.expected_display in self.dialogs[1]
                if self.case == "unknown":
                    return give(b, "Command")
                if self.case == "ui-fail":
                    return -1
            self.put(
                b, self.buttons[int(self.case != ("cancel" if first else "decline"))]
            )
            return 0
        if name == "Command.0":
            self.put(c, a)
            return 0
        return super().ui(name, a, b, c, d)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return (0x123ABCDE + self.clock) & 0xFFFFFFFF
        if name == "Sleep" and a != 33:
            assert a == 250
            self.clock += a
            if self.case == "gap" and self.reads == 1:
                self.clock += 16000
            if self.remote:
                return self.indicate(self.remote.pop(0))
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def answer_for(self, key):
        self.trace.append(key)
        if key == NAS:
            if self.case == "stale":
                self.clock += 5100
            return self.serving
        if key == DIAL:
            assert self.trace == [NAS, VOICE, DIAL] and not self.closed
            return self.response
        if key == END:
            assert self.trace.count(END) == 1 and self.trace[-2] == VOICE
            self.end_at = self.clock
            return self.end_response
        assert key == VOICE
        if DIAL not in self.trace:
            return self.pre
        self.reads += 1
        if self.end_at is not None and self.case != "stuck":
            return EMPTY
        return self.rows.pop(0) if self.rows else self.after


class Sim(Driver, Phone):
    def __init__(self, case="normal"):
        super().__init__(case, True)
        self.setup(case)

    def dispatch(self, name, a, b, c, d, p):
        if name == "qmi_client_get_service_list":
            sid = self.get(a + 8)
            assert sid in (3, 9)
            Phone.dispatch(self, name, a, b, c, d, p)
            self.put(b, 0x100201 if sid == 9 else 0x100101)
            if self.case == "missing-voice" and sid == 9:
                self.put(c, 0)
            return 0
        if name == "qmi_client_init":
            if self.get(b + 8) == 9:
                assert c and d
                self.cb, self.ctx = c, d
            else:
                assert not c and not d
            return Phone.dispatch(self, name, a, b, 0, 0, p)
        if name == "qmi_client_send_raw_msg_sync":
            key = (a - 1000, b)
            assert p[1] == 16384 and p[3] in (1000, 2000, 5000)
            assert bytes(self.u.mem_read(c, d)) == self.expected_bodies[key]
            if key == DIAL:
                self.dial_ptr = c
            if self.raw:
                assert not any(self.u.mem_read(self.raw, 16384))
            self.raw = p[0]
            data = self.answer_for(key)
            if data is None:
                return -3
            self.u.mem_write(p[0], data)
            self.put(p[2], len(data))
            return 0
        if name == "resume":
            self.u.reg_write(UC_ARM_REG_SP, self.u.reg_read(UC_ARM_REG_SP) + 8)
            self.u.reg_write(UC_ARM_REG_LR, self.ret)
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def indicate(self, body):
        sp = self.u.reg_read(UC_ARM_REG_SP) - 8
        self.u.reg_write(UC_ARM_REG_SP, sp)
        self.put(sp, self.ctx)
        self.ret = self.u.reg_read(UC_ARM_REG_LR)
        self.u.reg_write(UC_ARM_REG_LR, self.trap("resume"))
        addr = 0x7001F900
        self.u.mem_write(addr, body)
        for reg, arg in zip(REGS[1:], (46, addr, len(body))):
            self.u.reg_write(reg, arg)
        self.u.reg_write(UC_ARM_REG_PC, self.cb)
        return 1009


class Original(Driver, Factory):
    versions: ClassVar = {3: (1, 25), 9: (2, 1)}

    def __init__(self):
        super().__init__()
        self.setup()

    def expected(self, sid, msg):
        return self.expected_bodies[sid, msg]

    def respond(self, sid, msg, req):
        return self.answer_for((sid, msg))


class TapEnd(Sim):
    """Run real UI code between polls, with a fresh stack for each thread."""

    waits = 0

    def dispatch(self, name, a, b, c, d, p):
        if name == "Sleep" and a == 250 and self.reads == 1:
            self.u.emu_stop()
        if name == "WaitForSingleObject":
            self.waits += 1
            if self.waits == 1:
                self.closed = True
                return 258
            assert self.waits == 2
            self.u.emu_stop()
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def resume(self, ctx, rc):
        self.u.context_restore(ctx)
        self.u.reg_write(UC_ARM_REG_R0, rc)
        self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=8000000)
        return self.u.context_save()

    def interleave(self):
        self.invoke(self.entry)
        core = self.u.context_save()
        out = 0x7001F000
        self.invoke(self.get(self.get(self.source) + 24), self.source, out)
        view = self.get(out)

        def call(n, *args):
            return self.invoke(self.get(self.get(view) + 4 * n), view, *args)

        call(6, 0)
        call(7, self.obj("Window"))
        call(8, 0)
        call(9)
        ui = self.u.context_save()
        self.invoke(*self.worker, stack=STACK - 0x8000)
        worker = self.u.context_save()
        assert self.trace == [NAS, VOICE, DIAL, VOICE]
        ui = self.resume(ui, 43)
        assert self.waits == 2
        self.resume(worker, 0)
        assert self.u.reg_read(UC_ARM_REG_PC) == STOP
        self.resume(ui, 0)
        call(10)
        self.resume(core, 0)


class TrialTests(unittest.TestCase):
    def check(self, t, code):
        log = t.execute()
        self.assertEqual(t.exit, code, t.msg)
        self.assertLessEqual(t.trace.count(DIAL), 1)
        self.assertLessEqual(t.trace.count(END), 1)
        screen = t.dialogs[-1]
        self.assertLessEqual(len(screen.splitlines()), 11)
        self.assertLessEqual(max(map(len, screen.splitlines())), 30)
        self.assertEqual(code == 4, "CHECK CALL" in screen)
        for value in ("PRIVATE", LOCAL, TARGET, DISPLAY):
            self.assertNotIn(value, log + "".join(t.debug) + screen)
        if t.raw:
            self.assertFalse(any(t.u.mem_read(t.raw, 16384)))
        self.assertNotIn(
            TARGET.encode(),
            t.u.mem_read(self.base_of(t), t.pe.OPTIONAL_HEADER.SizeOfImage),
        )
        return screen

    @staticmethod
    def base_of(t):
        return t.pe.OPTIONAL_HEADER.ImageBase

    def test_cancel(self):
        for case in (
            "cancel",
            "picker-back",
            "picker-null",
            "no-picker",
            "none",
            "two",
            "decline",
            "back-confirm",
            "unknown",
            "ui-fail",
            "no-end",
            "too-early",
        ):
            with self.subTest(case=case):
                t = Sim(case)
                self.assertEqual(t.execute(), "")
                self.assertFalse(t.trace or t.opens or t.seen or hasattr(t, "worker"))
                self.assertNotIn(
                    TARGET.encode(),
                    t.u.mem_read(self.base_of(t), t.pe.OPTIONAL_HEADER.SizeOfImage),
                )

    def test_number_validation(self):
        for value in (
            "",
            "0",
            "1" * 8,
            "9" * 8,
            "0" * 10,
            LOCAL + "0",
            "+" + LOCAL,
            "65" + LOCAL,
            "+1" + LOCAL,
            LOCAL + ";123",
            LOCAL + ",",
            LOCAL + "#",
            "*" + LOCAL,
            "8\n" + "0" * 7,
            "８" + "0" * 7,
            "8" * 64,
        ):
            t = Sim()
            t.pick = value
            t.execute()
            self.assertFalse(t.trace or t.opens)
            self.assertIn("No call. Picker 5", t.msg)
        for value in (LOCAL, TARGET, DISPLAY, "+65 " + LOCAL[:4] + "-" + LOCAL[4:]):
            t = Sim()
            t.pick = value
            self.check(t, 0)
            self.assertIn(DISPLAY, t.dialogs[1])
            self.assertEqual(t.trace.count(DIAL), 1)

    def test_preflight_blocks_dial(self):
        for case in ("missing-voice", "no-open", "release-failed", "stale"):
            t = Sim(case)
            self.check(t, 4 if case == "release-failed" else 1)
            self.assertNotIn(DIAL, t.trace)
        for case, code in [("denied", 10), ("export", 11)]:
            t = Sim(case)
            self.check(t, code)
            self.assertFalse(t.trace)
        for packet in (
            None,
            OK,
            serving(reg=0),
            serving(mcc=1),
            serving(rat=5),
            serving(home=0),
            serving()[:-1],
            serving() + tlv(16, b"\x01"),
        ):
            t = Sim()
            t.serving = packet
            self.check(t, 1)
            self.assertEqual(t.trace, [NAS])
        for pre in (snapshot(row()), None, error(3), OK, EMPTY + EMPTY, EMPTY[:-1]):
            t = Sim()
            t.pre = pre
            self.check(t, 1)
            self.assertEqual(t.trace, [NAS, VOICE])

    def test_results(self):
        t = Sim()
        out = self.check(t, 0)
        self.assertIn("IP+LTE 1  Talk 1", out)
        self.assertIn("Talk 1  End 1  Why 145", out)
        self.assertIn("Stop -  Idle 1", out)
        self.assertNotIn(END, t.trace)
        t = Sim()
        t.rows = [snapshot(row(1, 0, 0)), snapshot(row(9, 0, 0), reason=145)]
        out = self.check(t, 3)
        self.assertIn("Setup 1  Alert 0", out)
        self.assertIn("Talk 0  End 1  Why 145", out)
        t = Sim()
        t.response = REJECT
        t.rows = []
        out = self.check(t, 2)
        self.assertIn("Dial Q14", out)
        self.assertIn("Why 145", out)
        self.assertNotIn(END, t.trace)

    def test_async_before_end(self):
        t = Sim()
        t.rows = []
        t.remote = [
            snapshot(row(1), event=True),
            snapshot(row(), event=True),
            snapshot(row(9), event=True, reason=145),
        ]
        self.assertIn("Events 3", self.check(t, 0))
        self.assertNotIn(END, t.trace)

    def test_user_hangup(self):
        t = TapEnd()
        t.interleave()
        self.assertEqual(t.exit, 3, t.msg)
        self.assertEqual(t.trace.count(END), 1)
        self.assertEqual(t.end_at, 250)
        self.assertIn("Stop OK tap  Idle 1", t.dialogs[-1])
        t = TapEnd()
        t.rows = [snapshot(row(1)), snapshot(row(key=4))]
        t.interleave()
        self.assertEqual(t.exit, 4, t.msg)
        self.assertNotIn(END, t.trace)

    def test_no_speculative_end(self):
        for reply in (
            None,
            OK,
            ACCEPT + OK,
            ACCEPT + tlv(18, b"\1"),
            OK + tlv(16, b"\x00"),
            OK + tlv(16, b"\xff"),
            error(3) + tlv(16, b"\1"),
        ):
            t = Sim()
            t.response = reply
            t.rows = []
            t.after = snapshot(row())
            self.check(t, 4)
            self.assertNotIn(END, t.trace)
        for changed in (
            row(key=4),
            row(direction=2),
            row(conference=1),
            row(kind=9),
            row(8),
            row(9),
        ):
            t = Sim()
            t.rows = [snapshot(row(1)), snapshot(changed)]
            t.after = snapshot(row(1))
            self.check(t, 4)
            self.assertNotIn(END, t.trace)
        t = Sim("gap")
        t.rows = []
        t.after = snapshot(row())
        self.check(t, 4)
        self.assertNotIn(END, t.trace)

    def test_timer(self):
        for case, code, ack in [
            ("ok", 3, ACCEPT),
            ("stuck", 4, ACCEPT),
            ("lost", 4, None),
            ("fail", 4, error(3)),
            ("wrong-id", 4, OK + tlv(16, b"\x07")),
        ]:
            t = Sim(case)
            t.rows = []
            t.after = snapshot(row(1))
            t.end_response = ack
            out = self.check(t, code)
            self.assertEqual(t.end_at, 15000)
            self.assertEqual(t.trace.count(END), 1)
            if code != 4:
                self.assertIn("Stop OK auto  Idle 1", out)

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_factory_client(self):
        t = Original()
        t.rows = []
        t.after = snapshot(row())
        self.assertIn("Stop OK auto  Idle 1", self.check(t, 0))
        self.assertEqual(t.links, [0, 0])
        self.assertEqual([(s, m) for s, m, _ in t.frames], t.trace)
        t = Original()
        t.response = REJECT
        t.rows = []
        self.assertIn("Dial Q14", self.check(t, 2))

    @unittest.skipUnless(
        all(p.is_file() for p in (S4, S800, CLIENT4, CLIENT8)), "Prepare both RILs"
    )
    def test_both_factory_codecs(self):
        for path, dll in [(S4, CLIENT4), (S800, CLIENT8)]:
            radio = Radio(dll)
            for msg, direction, samples in [
                (32, 0, [BODY]),
                (32, 1, [ACCEPT, REJECT]),
                (33, 0, [HANG]),
                (33, 1, [ACCEPT]),
            ]:
                size, encode = codec(path, msg, direction)
                for wire in samples:
                    out = radio.decode(9, direction, msg, wire, size)
                    self.assertEqual(encode(out), wire)
