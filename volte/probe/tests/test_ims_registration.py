"""0.40 and 0.41. Execute both workers in an ARM VM. The SIM, service replies,
storage and button presses are in-memory fixtures. No network or device.
"""

import unittest
from typing import ClassVar

from test_arm import STACK, STOP, Phone, tlv, word
from test_call_watch import CALL, EMPTY
from test_directory import Q_PATH
from test_dm import dm
from test_lte_trial import Driver, serving
from test_outgoing import CLIENT4, CLIENT8, S4, S800, Radio, codec
from test_radio import DM, PROXY, RADIO, Phone13, dm_value
from test_radio import error as ril_error
from test_status import OK, error
from test_stock import DLL
from test_transport import Factory
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0

ATTACH, IDLE, SYSTEM = (3, 36), (9, 47), (3, 77)
GET, SET, REG, VOICE = (18, 38), (18, 33), (33, 32), (33, 33)
CHECK = [REG, VOICE, SYSTEM, ATTACH, IDLE, GET]
ON = OK + tlv(19, b"\1")
OFF = OK + tlv(19, b"\0")
Q3 = error(3)
YES = OK + tlv(16, b"\1") + tlv(18, word(2))
NO = OK + tlv(16, b"\0") + tlv(18, word(0))
FULL = OK + tlv(17, word(2)) + tlv(20, word(1))
ZERO = OK + tlv(17, word(0))
MARK, BACK = "Ims40-register.bin", "Ims40-restore.bin"
START = b"IM\x28\x01"
ALLOW = START + b"A"


class Environment(Driver):
    settings = DM
    variant = ""
    frame_sizes = (7, 11)

    def begin(self, case):
        self.setup(case)
        self.serving = serving(home=0)
        self.storage = {}
        self.stage = 0
        self.accepted = False
        self.dm = []
        self.windows = []
        self.callback = 0
        self.seen_mode = ON
        self.replies = {}
        self.applied = OK
        self.pre_reg = NO
        self.pre_voice = ZERO
        self.post_reg = YES
        self.post_voice = FULL
        self.readback = OFF
        self.target = 0
        self.try_once = False
        self.changes = []
        self.calls = EMPTY
        self.shown = []
        self.active_file = None
        self.pending_worker = None
        self.flush = 0

    def ui(self, name, a, b, c, d):
        if name == "Window.17":
            self.put(b, int(not (self.case == "hidden" and self.accepted)))
            return 0
        if name == "MessageDialog.7":
            self.config = []
            self.shown.append(self.string(c))
        if name == "Info.7" and self.case == "back" and self.stage == 1:
            self.put(b, 2)
            return 0
        if name == "Operation.8":
            assert self.config == ["Dialog.10", "Dialog.12"]
            if not self.stage:
                assert not self.trace and not self.log
                pair = ["Close", "Check"]
                choice = self.case != "cancel"
            else:
                pair = ["Cancel", "Restore" if self.target else "Register"]
                if self.try_once:
                    pair = ["Cancel", "Try once"]
                    assert self.shown[-1] == "Confirm IMS change"
                    warning = self.dialogs[-1]
                    for line in (
                        "Turn IMS test mode off once?",
                        "Original value unknown.",
                        "No verified undo.",
                        "persist after reboot",
                        "calls or SMS",
                        "Roaming charges may apply.",
                    ):
                        assert line in warning
                assert self.stage == 1 and self.trace == CHECK and SET not in self.trace
                assert "persist" in self.dialogs[-1]
                choice = self.case != "decline"
                self.accepted = choice
            assert [self.labels[x] for x in self.buttons] == pair
            pick = self.buttons[int(choice)]
            if self.stage and self.case == "unknown":
                pick = self.obj("Command")
            self.put(b, pick)
            return 0
        if name == "CreateThread":
            self.pending_worker = (c, d)
            self.stage += 1
            self.u.emu_stop()
            return 0
        return super().ui(name, a, b, c, d)

    def dispatch(self, name, a, b, c, d, p):
        if name == "Sleep":
            assert a in (25, 33, 400, 2000)
            self.clock += a
            return 0
        if name == "LoadLibraryExW" and self.string(a).endswith("rilProxy.dll"):
            assert self.string(a) == r"C:\Windows\System32\rilProxy.dll"
            return PROXY
        if name == "GetProcAddress" and a == PROXY:
            fn = self.string(b, False)
            assert fn in ("RIL_Initialize", "RIL_Deinitialize", DM)
            return self.trap(fn)
        if name == "RIL_Initialize":
            assert not self.callback and a == 1 and b and c and not d and p[1]
            self.callback = b
            self.cookie = p[1]
            self.put(p[3], RADIO)
            return 0
        if name == DM:
            assert a == RADIO and b not in self.dm and c == 0 and d == 7
            self.dm.append(b)
            value = self.windows.pop(0) if self.windows else ril_error(0x81000001)
            if value is None:
                return 0
            return Phone13.deliver(self, b, *value)
        if name == "RIL_Deinitialize":
            assert self.callback and a == RADIO
            self.callback = 0
            return 0
        if name == "resume":
            return Phone13.dispatch(self, name, a, b, c, d, p)
        if name == "CreateFileW":
            path = self.string(a)
            short = path.rsplit("\\", 1)[1]
            if short.startswith("LumiaQmiProbe-"):
                assert b == 0x40000000 and p[0] == 1
                return -1 if self.case == "no-file" else 42
            assert (
                short in (MARK, BACK) and path == "C:\\Data\\Test\\LocalState\\" + short
            )
            self.active_file = short
            if b == 0x80000000:
                assert p[0] == 3
                return 55 if short in self.storage else -1
            assert b == 0x40000000 and p[0] == 1 and self.accepted
            if short in self.storage or self.case == "busy-file":
                return -1
            self.storage[short] = b""
            return 55
        if name == "GetLastError":
            return 5 if self.case == "no-file" else 2
        if name == "ReadFile" and a == 55:
            data = self.storage[self.active_file][:c]
            self.u.mem_write(b, data)
            self.put(d, len(data))
            return 1
        if name == "WriteFile" and a == 55:
            self.storage[self.active_file] += bytes(self.u.mem_read(b, c))
            self.put(d, c)
            return 1
        if name == "FlushFileBuffers":
            if a == 55:
                self.flush += 1
                return int(
                    self.case != "broken"
                    and not (self.case == "lost-ack" and self.flush == 2)
                )
            return int(self.case != "log-error")
        if name == "qmi_client_get_service_list":
            rc = Phone.dispatch(self, name, a, b, c, d, p)
            sid = self.get(a + 8)
            self.put(b, 0x100201 if sid == 9 else 0x100101)
            if self.case == "duplicate" and sid == 18:
                self.put(b + 20, 0x100101)
                self.put(c, 2)
                self.put(d, 2)
            return rc
        if name == "qmi_client_send_raw_msg_sync":
            sid = a - 1000
            assert p[1] == 16384 and p[3] == (3500 if (sid, b) == SET else 1200)
            req = bytes(self.u.mem_read(c, d))
            assert req == self.expected(sid, b)
            if self.raw:
                assert not any(self.u.mem_read(self.raw, 16384))
            self.raw = p[0]
            data = self.respond(sid, b, req)
            if data is None:
                return -3
            self.u.mem_write(p[0], data)
            self.put(p[2], len(data))
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def expected(self, sid, msg):
        key = (sid, msg)
        assert key in CHECK or key == SET
        return tlv(18, bytes([self.target])) if key == SET else b""

    def respond(self, sid, msg, data):
        key = (sid, msg)
        self.trace.append(key)
        if key == SET:
            self.changes.append(data)
            assert self.trace == CHECK * 2 + [SET]
            assert self.accepted and self.flush == 1
            assert self.storage[BACK if self.target else MARK][:3] == b"IM\x28"
            assert b"consent=" in self.log
            self.clock += 31
            return self.applied
        after = SET in self.trace
        if self.case == "stale" and key == GET and self.stage == 2:
            self.clock += 7500
        if self.case == "transient" and after and key in (REG, VOICE):
            i = self.trace.count(key) - 2
            if i == 1:
                return YES if key == REG else FULL
            if i == 2 and key == REG:
                return NO + tlv(17, b"\x93\1")
        if (self.stage, key) in self.replies and not after:
            return self.replies[self.stage, key]
        return {
            ATTACH: self.serving,
            IDLE: self.calls,
            SYSTEM: OK
            + tlv(0x29, b"\1")
            + tlv(0x2A, word(1 if after and self.post_voice == FULL else 3)),
            GET: self.readback if after else self.seen_mode,
            REG: self.post_reg if after else self.pre_reg,
            VOICE: self.post_voice if after else self.pre_voice,
        }[key]

    def execute(self):
        self.invoke(self.entry)
        out = 0x7001F000
        self.invoke(self.get(self.get(self.source) + 24), self.source, out)
        view = self.get(out)

        def call(n, *args):
            return self.invoke(self.get(self.get(view) + 4 * n), view, *args)

        call(6, 0)
        call(7, self.obj("Window"))
        call(8, 0)
        call(9)
        while self.pending_worker:
            assert self.stage <= 2
            ui = self.u.context_save()
            work, self.pending_worker = self.pending_worker, None
            self.exit = self.invoke(*work, stack=STACK - 0x8000)
            assert self.u.reg_read(UC_ARM_REG_PC) == STOP
            self.u.context_restore(ui)
            self.u.reg_write(UC_ARM_REG_R0, 43)
            self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=1500000)
        assert self.u.reg_read(UC_ARM_REG_PC) == STOP
        call(10)
        assert self.opens == self.released and not self.callback
        assert self.trace.count(SET) <= 1
        assert b"PRIVATE" not in self.log and "PRIVATE" not in self.msg + "".join(
            self.debug
        )
        if self.raw:
            assert not any(self.u.mem_read(self.raw, 16384))
        return self.dialogs[-1]


class Simulated(Environment, Phone):
    def __init__(self, case="normal"):
        Phone.__init__(self, case, True)
        self.begin(case)


class Original(Environment, Factory):
    versions: ClassVar = {3: (1, 25), 9: (2, 1), 18: (1, 0), 33: (1, 0)}

    def __init__(self):
        Factory.__init__(self)
        self.begin("normal")


class Simulated40(Simulated):
    variant = "ReadMode"


class Original40(Original):
    variant = "ReadMode"


def observed(t):
    # The 0.40 screen. Both manager and IMSA returned internal errors.
    t.serving = serving()
    t.try_once = True
    t.seen_mode = t.pre_reg = t.pre_voice = Q3
    t.readback = t.post_reg = t.post_voice = Q3
    t.applied = Q3
    return t


class RegistrationTests(unittest.TestCase):
    def test_confirmed(self):
        t = Simulated()
        t.post_reg += tlv(19, b"PRIVATE-ID")
        out = t.execute()
        self.assertEqual(t.exit, 0, out)
        self.assertEqual(t.storage, {MARK: ALLOW})
        self.assertIn("IMS + cell voice", out)
        self.assertIn("Set 0 OK  31ms", out)
        self.assertIn("Reads 2", out)
        self.assertEqual(
            t.trace, CHECK * 2 + [SET, REG, VOICE, REG, VOICE, GET, SYSTEM]
        )

    @unittest.skipUnless(
        Q_PATH.is_file() and DLL.is_file(), "Prepare 925 QCCI and QMUX"
    )
    def test_factory(self):
        t = Original()
        out = t.execute()
        self.assertEqual(t.exit, 0, out)
        self.assertEqual([(s, m) for s, m, _ in t.frames], t.trace)
        self.assertEqual(t.trace.count(SET), 1)

    @unittest.skipUnless(
        all(f.is_file() for f in (S4, S800, CLIENT4, CLIENT8)), "Prepare both drivers"
    )
    def test_both_factory_writes(self):
        for path, client in [(S4, CLIENT4), (S800, CLIENT8)]:
            radio = Radio(client)
            n, encode = codec(path, 33, 0, service=18)
            self.assertEqual(n, 264)
            for bit in (0, 1):
                record = dm(path, 7, True, bit)
                self.assertEqual(record[:-1], ("request", 8, 33, 264, 16))
                frame = tlv(18, bytes([bit]))
                self.assertEqual(encode(record[-1]), frame)
                self.assertEqual(radio.decode(18, 0, 33, frame, n), record[-1])

    def test_no_mutation(self):
        for case in (
            "cancel",
            "decline",
            "back",
            "unknown",
            "no-file",
            "broken",
            "log-error",
            "busy-file",
            "stale",
            "hidden",
            "duplicate",
            "release-failed",
        ):
            with self.subTest(case=case):
                t = Simulated(case)
                t.execute()
                self.assertNotIn(SET, t.trace)
                if case == "cancel":
                    self.assertFalse(t.trace)
                if case in ("decline", "unknown", "back", "hidden"):
                    self.assertEqual(t.trace, CHECK)

    def test_initial_or_changed_gate(self):
        for key, reply in [
            (ATTACH, serving(reg=0)),
            (ATTACH, serving(rat=4)),
            (ATTACH, OK),
            (IDLE, CALL),
            (IDLE, OK),
            (IDLE, EMPTY + tlv(16, b"\0")),
            (SYSTEM, OK + tlv(42, word(1))),
            (SYSTEM, error(14)),
            (GET, None),
            (GET, OFF),
            (GET, OK),
            (GET, OK + tlv(19, b"\2")),
            (GET, ON + tlv(19, b"\1")),
            (GET, ON + OK),
            (GET, ON + b"\0"),
            (GET, Q3 + tlv(19, b"\1")),
            (GET, error(71)),
            (REG, YES),
            (REG, OK + tlv(18, word(1))),
            (REG, OK + tlv(18, word(3))),
            (REG, None),
            (VOICE, FULL),
            (VOICE, OK + tlv(17, word(1))),
        ]:
            for phase in (1, 2):
                with self.subTest(phase=phase, key=key, reply=reply):
                    t = Simulated()
                    t.replies[phase, key] = reply
                    t.execute()
                    self.assertNotIn(SET, t.trace)
                    self.assertFalse(t.storage)

    def test_lost_or_rejected_write(self):
        for reply, code in [
            (None, 4),
            (OK + OK, 4),
            (Q3, 2),
            (error(14), 2),
            (OK + tlv(16, b"\2"), 4),
        ]:
            with self.subTest(reply=reply):
                t = Simulated()
                t.applied = reply
                t.post_reg = t.post_voice = t.readback = Q3
                out = t.execute()
                self.assertEqual(t.exit, code, out)
                self.assertEqual(t.storage, {MARK: START})
                self.assertEqual(t.trace.count(SET), 1)
                self.assertIn("IMS unknown", out)
                if code == 2:
                    self.assertIn("Reads 1", out)
                later = Simulated()
                later.storage = t.storage
                later.execute()
                self.assertNotIn(SET, later.trace)
        t = Simulated("lost-ack")
        t.execute()
        self.assertEqual(t.exit, 4)
        self.assertEqual(t.trace.count(SET), 1)

    def test_independent_registration_and_voice(self):
        for reg, voice, code, label in [
            (NO, ZERO, 3, "Unregistered"),
            (Q3, Q3, 3, "IMS unknown"),
            (OK, ZERO, 3, "IMS unknown"),
            (OK + tlv(16, b"\1"), ZERO, 0, "IMS registered"),
            (OK + tlv(18, word(2)), FULL, 0, "IMS + cell voice"),
            (OK + tlv(16, b"\0") + tlv(18, word(2)), FULL, 3, "Unregistered"),
            (OK + tlv(18, word(1)), ZERO, 3, "Registering"),
            (OK + tlv(18, word(3)), FULL, 3, "Limited IMS"),
            (YES, OK + tlv(17, word(2)) + tlv(20, word(0)), 0, "IMS registered"),
            (error(3) + tlv(16, b"\1"), FULL, 3, "IMS unknown"),
        ]:
            with self.subTest(reg=reg, voice=voice):
                t = Simulated()
                t.post_reg = reg
                t.post_voice = voice
                out = t.execute()
                self.assertEqual(t.exit, code, out)
                self.assertIn(label, out)
                self.assertLessEqual(len(out.splitlines()), 11)
                self.assertLessEqual(max(map(len, out.splitlines())), 30)
        t = Simulated("transient")
        t.post_reg = NO
        t.post_voice = ZERO
        out = t.execute()
        self.assertEqual(t.exit, 3, out)
        self.assertIn("Seen 1/1", out)
        self.assertIn("Err 403", out)
        self.assertIn("22000ms", out)

    def test_local_rollback(self):
        t = Simulated()
        t.execute()
        later = Simulated()
        later.storage = t.storage
        later.target = 1
        later.seen_mode, later.readback = OFF, ON
        later.pre_reg, later.pre_voice = YES, FULL
        later.post_reg, later.post_voice = NO, ZERO
        out = later.execute()
        self.assertEqual(later.exit, 5, out)
        self.assertIn("Set 1 OK", out)
        self.assertEqual(later.trace.count(SET), 1)
        for storage in [
            later.storage,
            {MARK: START},
            {MARK: ALLOW + b"X"},
            {MARK: b"IM\x28\xffA"},
            {BACK: ALLOW},
        ]:
            for value in (ON, OFF):
                t = Simulated()
                t.storage = storage
                t.seen_mode = value
                t.execute()
                self.assertNotIn(SET, t.trace)

    def test_no_registration_needed(self):
        t = Simulated()
        t.pre_reg, t.pre_voice = YES, FULL
        self.assertIn("IMS + cell voice", t.execute())
        self.assertEqual(t.exit, 0)
        self.assertNotIn(SET, t.trace)

    def test_driver_fallback(self):
        t = Simulated()
        t.seen_mode = t.readback = Q3
        t.windows = [dm_value(1), dm_value(1), dm_value(0)]
        out = t.execute()
        self.assertEqual(t.exit, 0, out)
        self.assertIn("Test W1 to W0", out)
        self.assertEqual(t.storage, {MARK: ALLOW})
        self.assertEqual(len(t.dm), 3)
        for first in (
            None,
            (1, word(528)),
            dm_value(2),
            dm_value(0),
            ril_error(0x81000005),
        ):
            with self.subTest(first=first):
                t = Simulated()
                t.seen_mode = Q3
                t.windows = [first]
                t.execute()
                self.assertNotIn(SET, t.trace)
        t = Simulated()
        t.seen_mode = Q3
        t.windows = [dm_value(1), dm_value(0)]
        t.execute()
        self.assertNotIn(SET, t.trace)

    @unittest.skipUnless(S800.is_file() and CLIENT8.is_file(), "Prepare the 1520 radio")
    def test_status_wire(self):
        radio = Radio(CLIENT8)
        for mid, size, wire in [
            (32, 20, YES),
            (32, 20, OK + tlv(16, b"\0") + tlv(17, b"\x93\1") + tlv(18, word(0))),
            (33, 88, FULL),
        ]:
            n, encode = codec(S800, mid, 1, service=33)
            self.assertEqual(n, size)
            self.assertEqual(encode(radio.decode(33, 1, mid, wire, n)), wire)

    def test_040_rm892(self):
        expected = [
            "IMS unknown  Exit 1",
            "Gate mode unknown",
            "Test Q3/F  R0",
            "No set  LTE OK  Calls OK",
            "IMSA Q3/Q3",
            "Reg ?/?  Err ?",
            "Voice ?  RAT ?",
            "Domain 3  IMS 1",
            "Rel 5/5",
        ]
        # Synthetic frames consistent with the display. This is not a
        # packet capture. In particular, the support flag can be true
        # when both IMSA replies are errors and no SET was submitted.
        for cls in (Simulated40, Original40):
            if cls is Original40 and not (Q_PATH.is_file() and DLL.is_file()):
                continue
            with self.subTest(model=cls.__name__):
                t = cls()
                t.serving = serving()
                t.seen_mode = t.pre_reg = t.pre_voice = Q3
                self.assertEqual(t.execute().splitlines(), expected)
                self.assertEqual(t.trace, CHECK)
                self.assertEqual(len(t.dm), 1)
                self.assertFalse(t.storage)
                if cls is Original40:
                    self.assertEqual([(s, m) for s, m, _ in t.frames], CHECK)

    @unittest.skipUnless(S4.is_file() and CLIENT4.is_file(), "Prepare the 925 radio")
    def test_040_driver_error_is_ambiguous(self):
        # WMRil's item 7 F cannot tell Q3 from a successful GET missing
        # the optional mode. An invalid command uses a different failure.
        radio = Radio(CLIENT4)
        for wire, expected in (
            (Q3, 0x81000001),
            (OK, 0x81000001),
            (Q3 + tlv(19, b"\0"), 0x81000001),
            (error(71), 0x81000005),
        ):
            with self.subTest(wire=wire):
                decoded = radio.decode(18, 1, 0x26, wire, 280)
                self.assertEqual(dm(S4, 7, response=decoded), ("err", expected))

    @unittest.skipUnless(
        all(f.is_file() for f in (S4, S800, CLIENT4, CLIENT8)), "Prepare both drivers"
    )
    def test_manager_ack_contains_no_backup(self):
        # Both stock codecs use an optional one-byte settings result.
        # Their decoded SET reply contains no previous mode.
        for path, client in [(S4, CLIENT4), (S800, CLIENT8)]:
            radio = Radio(client)
            size, encode = codec(path, 33, 1, service=18)
            self.assertEqual(size, 16)
            for wire, expected in (
                (OK, bytes(16)),
                (Q3, word(1) + word(3) + bytes(8)),
                (error(54) + tlv(16, b"\x01"), word(1) + word(54) + word(1) + word(1)),
            ):
                decoded = radio.decode(18, 1, 33, wire, size)
                self.assertEqual(decoded, expected)
                self.assertEqual(encode(decoded), wire)

    def test_explicit_set_rejection(self):
        t = Simulated()
        t.pre_reg = t.pre_voice = t.post_reg = t.post_voice = Q3
        t.applied = Q3
        t.readback = ON
        out = t.execute()
        self.assertEqual(t.exit, 2, out)
        self.assertIn("Set 0 Q3", out)
        self.assertEqual(t.trace.count(SET), 1)
        self.assertEqual(t.storage, {MARK: START})
        self.assertIn("Reads 1", out)


class OneAttempt(unittest.TestCase):
    def test_rm892_request_with_stock_client(self):
        for cls in (Simulated, Original):
            if cls is Original and not (Q_PATH.is_file() and DLL.is_file()):
                continue
            with self.subTest(model=cls.__name__):
                t = observed(cls())
                out = t.execute()
                self.assertEqual(t.shown[:2], ["IMS check 0.41", "Confirm IMS change"])
                self.assertEqual(t.exit, 2, out)
                self.assertIn("Test Q3/F to Q3/F  R0", out)
                self.assertIn("Set 0 Q3", out)
                self.assertIn("Reads 1", out)
                self.assertEqual(t.storage, {MARK: b"IM\x28\xff"})
                self.assertEqual(len(t.dm), 3)
                self.assertEqual(t.trace, CHECK * 2 + [SET, REG, VOICE, GET, SYSTEM])
                if cls is Original:
                    self.assertEqual([(a, b) for a, b, _ in t.frames], t.trace)
                self.assertEqual(t.changes, [b"\x12\x01\x00\x00"])

    def test_no_consent_no_set(self):
        for case in (
            "cancel",
            "decline",
            "back",
            "unknown",
            "hidden",
            "stale",
            "no-file",
            "broken",
            "log-error",
            "busy-file",
            "duplicate",
            "release-failed",
        ):
            with self.subTest(case=case):
                t = observed(Simulated(case))
                out = t.execute()
                self.assertNotIn(SET, t.trace)
                if case == "decline":
                    self.assertIn("No set", out)
                    self.assertEqual(t.trace, CHECK)
                    self.assertFalse(t.storage)

    def test_other_failures_do_not_offer_a_change(self):
        for key, reply in (
            (ATTACH, serving(rat=4)),
            (ATTACH, serving(reg=0)),
            (IDLE, CALL),
            (SYSTEM, OK),
            (SYSTEM, OK + tlv(41, b"\1") + tlv(42, word(1))),
            (SYSTEM, OK + tlv(41, b"\0") + tlv(42, word(3))),
            (GET, None),
            (GET, error(71)),
            (GET, Q3 + tlv(19, b"\1")),
            (GET, OFF),
            (REG, YES),
            (REG, NO),
            (REG, error(14)),
            (REG, Q3 + tlv(16, b"\0")),
            (VOICE, ZERO),
            (VOICE, FULL),
            (VOICE, None),
            (VOICE, Q3 + OK),
        ):
            for phase in (1, 2):
                with self.subTest(key=key, reply=reply, phase=phase):
                    t = observed(Simulated())
                    t.replies[phase, key] = reply
                    t.execute()
                    self.assertNotIn(SET, t.trace)
                    self.assertFalse(t.storage)
                    if phase == 1:
                        self.assertNotIn("Confirm IMS change", t.shown)

    def test_different_setting_after_confirmation(self):
        fail = ril_error(0x81000001)
        for w in (
            [fail, dm_value(0)],
            [fail, dm_value(1)],
            [fail, None],
            [fail, ril_error(0x81000005)],
            [fail, (1, word(528))],
            [dm_value(1), fail],
        ):
            t = observed(Simulated())
            t.try_once = w[0] == fail
            t.windows = w
            t.execute()
            self.assertNotIn(SET, t.trace)
            self.assertFalse(t.storage)
        t = observed(Simulated())
        t.replies[2, GET] = ON
        t.execute()
        self.assertNotIn(SET, t.trace)

    def test_never_repeat_or_restore_an_unknown_mode(self):
        for ack, code in ((OK, 3), (None, 4), (Q3, 2), (OK + OK, 4)):
            with self.subTest(ack=ack):
                t = observed(Simulated())
                t.applied = ack
                out = t.execute()
                self.assertEqual(t.exit, code, out)
                self.assertIn("IMS unknown", out)
                self.assertEqual(t.trace.count(SET), 1)
                self.assertEqual(
                    t.storage, {MARK: b"IM\x28\xff" + (b"A" if ack == OK else b"")}
                )
                for value in (ON, OFF, Q3):
                    later = observed(Simulated())
                    later.storage = t.storage
                    later.seen_mode = value
                    self.assertIn("Gate prior attempt", later.execute())
                    self.assertEqual(later.trace, CHECK)
        for record in ({MARK: START}, {MARK: ALLOW}, {BACK: ALLOW}, {MARK: b"IM"}):
            t = observed(Simulated())
            t.storage = record
            t.execute()
            self.assertEqual(t.trace, CHECK)

    def test_attempt_can_show_registration_even_without_mode_readback(self):
        for reply, label in ((ZERO, "IMS registered"), (FULL, "IMS + cell voice")):
            t = observed(Simulated())
            t.serving = serving(home=0)
            t.applied = OK
            t.post_reg, t.post_voice = YES, reply
            out = t.execute()
            self.assertIn(label, out)
            self.assertEqual(t.exit, 0, out)
            self.assertIn("Test Q3/F to Q3/F  R1", out)
            self.assertLessEqual(len(out.splitlines()), 11)
            self.assertLessEqual(max(map(len, out.splitlines())), 30)
            self.assertEqual(t.trace.count(SET), 1)
            self.assertEqual(t.storage, {MARK: b"IM\x28\xffA"})
