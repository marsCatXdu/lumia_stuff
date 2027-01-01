"""0.39. Recover intercepted 0.38 and 0.39 reports, including partial writes.
No handset access or persistent numbers. Graphics and transport are emulated.
"""

import unittest

from test_arm import tlv, word
from test_call_watch import PRIVATE, row, snapshot
from test_destinations import MAXIMUM, US, dial, select
from test_directory import Q_PATH
from test_lte_trial import DIAL, END, REJECT, VOICE
from test_outgoing import CLIENT4, CLIENT8, S4, S800, Radio, codec
from test_roaming import Client, Device, Manual
from test_stock import DLL

HEADER = b"LumiaQmiProbe 0.39 | manual LTE call | status only\r\n"
OLD = HEADER.replace(b"0.39", b"0.38")


def report(log, stamp=1, attrs=0):
    return f"LumiaQmiProbe-{stamp:08x}.txt", stamp, log, attrs


def ip(t, value=US):
    select(t, value, value)
    t.tap(value + "R")
    t.expected_bodies[DIAL] = (
        tlv(1, value.encode())
        + tlv(16, b"\2")
        + tlv(22, word(6))
        + tlv(24, word(3) + word(0))
    )
    return t


class Session:
    variant = "LastCall"
    open_keypad = False
    flushes = 0

    def ui(self, name, a, b, c, d):
        if name == "Operation.8":
            title = self.titles[-1]
            if title == "Last test":
                assert (
                    not self.trace
                    and not self.opens
                    and not self.log
                    and not self.draws
                )
                assert [self.labels[x] for x in self.buttons] == ["Close", "Keypad"]
                assert self.config == ["Dialog.10", "Dialog.12"]
                self.put(b, self.buttons[int(self.open_keypad)])
                return 0
            if title == "Confirm IP call":
                assert not self.trace and not self.opens
                assert [self.labels[x] for x in self.buttons] == ["Cancel", "Call"]
                assert self.config == ["Dialog.10", "Dialog.12"]
                assert (
                    self.dialogs[-1].splitlines()[0] == f"Call {self.expected_display}?"
                )
                assert "One IP voice request" in self.dialogs[-1]
                assert "Roaming and international rates" in self.dialogs[-1]
                self.reviewed = True
                if self.case == "leave":
                    self.hidden = 1
                self.put(b, self.buttons[int(self.case != "decline")])
                return 0
        return super().ui(name, a, b, c, d)

    def dispatch(self, name, a, b, c, d, p):
        if name == "FlushFileBuffers":
            self.flushes += 1
            if self.case == "write-fail" and b"armed=1\r\n" in self.log:
                return 0
        if name == "qmi_client_send_raw_msg_sync" and (a - 1000, b) == DIAL:
            assert (
                self.reviewed
                and self.flushes >= 3
                and self.log.endswith(b"armed=1\r\n")
            )
        if name == "WaitForSingleObject" and self.case == "covered":
            self.hidden = 180
        return super().dispatch(name, a, b, c, d, p)


class Current(Session, Device):
    pass


class TimedAttempt(Current):
    """One synthetic schedule consistent with the RM-892 totals, not a trace."""

    def answer_for(self, key):
        if key == DIAL:
            self.clock += 31
            self.rows = [snapshot(row(1, 0, 0))]
        elif key == VOICE and DIAL in self.trace:
            # With the worker's 250 ms sleeps this yields a 296 ms peak
            # gap. Give the final empty response five more milliseconds.
            self.clock += {0: 46, 60: 19}.get(self.reads, 14)
        elif key == END:
            self.remote.append(snapshot(row(9, 0, 0), event=True, reason=145))
        return super().answer_for(key)


class Original(Session, Client):
    pass


class Tap(Session, Manual):
    pass


class RecoveryTests(unittest.TestCase):
    def recovered(self, *logs):
        t = Current()
        t.history = list(logs)
        self.assertEqual(t.execute(), "")
        self.assertEqual(t.titles, ["Last test"])
        self.assertFalse(
            t.trace or t.seen or t.opens or t.reviewed or hasattr(t, "worker")
        )
        self.assertNotIn(US, t.msg)
        self.assertNotIn("PRIVATE", t.msg)
        self.assertLessEqual(len(t.msg.splitlines()), 11)
        self.assertLessEqual(max(map(len, t.msg.splitlines())), 30)
        return t.msg

    def run_call(self, t, code):
        t.open_keypad = True
        log = t.execute().encode()
        self.assertTrue(t.reviewed)
        self.assertEqual(t.exit, code, t.msg)
        self.assertEqual(t.trace.count(DIAL), 1)
        self.assertLessEqual(t.trace.count(END), 1)
        self.assertNotIn(t.expected_display.encode(), log)
        self.assertNotIn(t.expected_display, "".join(t.debug))
        self.assertTrue(log.startswith(HEADER))
        self.assertTrue(log.endswith(b"[end]\r\n"))
        self.assertLess(log.index(b"armed="), log.index(b"dial_state="))
        return log

    def test_actual_038_reports(self):
        for case, code, msg in [
            ("normal", 0, "Dial accepted"),
            ("reject", 2, "Dial rejected"),
            ("stale", 1, "Dial skipped"),
            ("notalk", 3, "Dial accepted"),
        ]:
            t = Device(case)
            if case == "reject":
                t.response = REJECT
                t.rows = []
            if case == "notalk":
                t.rows = [snapshot(row(1, 0, 0)), snapshot(row(9, 0, 0), reason=145)]
            log = t.execute().encode()
            self.assertEqual(t.exit, code)
            restored = self.recovered(report(log))
            self.assertIn(f"Probe 0.38  Exit {code}", restored)
            self.assertIn(msg, restored)
            self.assertIn("0.38 saved no reasons.", restored)
            self.assertNotIn("145", restored)

    def test_missing_stale_and_untrusted(self):
        self.assertIn("No saved", self.recovered())
        other = OLD.replace(b"0.38", b"0.37")
        self.assertIn("No saved", self.recovered(report(other)))
        t = Device()
        old = t.execute().encode()
        recent = HEADER + b"armed=1\r\n" + PRIVATE + b"\r\nwhy=" + US.encode() + b"\r\n"
        msg = self.recovered(
            report(old, 1),
            report(recent, 5),
            report(old, 4),
            report(old, 8, 0x400),
            report(other, 9),
        )
        self.assertIn("Probe 0.39  Partial", msg)
        self.assertIn("prepared, reply ?", msg)
        self.assertIn("Why ?", msg)
        self.assertNotIn("Dial accepted", msg)
        self.assertIn(
            "Dial unknown", self.recovered(report(OLD + b"qccium8960_loaded\r\n"))
        )

    def test_covered_and_relaunch(self):
        t = ip(Current("covered"))
        t.rows = [snapshot(row(1, 0, 0)), snapshot(row(9, 0, 0), reason=145)]
        log = self.run_call(t, 3)
        self.assertNotIn("Lumia QMI Probe 0.39", t.titles)
        out = self.recovered(report(log))
        self.assertIn("Probe 0.39  Exit 3", out)
        self.assertIn("State/T/M 1/0/0", out)
        self.assertIn("Alert 0", out)
        self.assertIn("End 1  Why 145", out)
        self.assertIn("Idle 1", out)

    def test_timer_and_equal_rank_setup(self):
        # Same selected row even if type or mode changed during origination.
        # Only an IP type and LTE mode together should raise the IP+LTE flag.
        for kind, mode, seen in [(0, 0, 0), (2, 0, 0), (0, 4, 0), (2, 4, 1)]:
            with self.subTest(kind=kind, mode=mode):
                t = ip(TimedAttempt())
                t.after = snapshot(row(1, kind, mode))
                log = self.run_call(t, 3)
                self.assertEqual(t.trace.count(END), 1)
                self.assertEqual(t.end_at, 15125)
                self.assertEqual(t.trace[-4:], [END, VOICE, VOICE, VOICE])
                self.assertEqual(
                    self.recovered(report(log)).splitlines(),
                    [
                        "Probe 0.39  Exit 3",
                        "Dial accepted",
                        "ms 31  Why ?",
                        "Setup 1  Alert 0",
                        "State/T/M 1/0/0",
                        f"IP+LTE {seen}  Talk 0",
                        "End 1  Why 145",
                        "Stop timer  Hidden 0",
                        "Time 15922  Gap 296",
                        "Idle 1  Check 0",
                    ],
                )

    def test_partial_at_each_phase(self):
        log = self.run_call(ip(Current()), 0)
        for before, expected in [
            (b"armed=", "Dial unknown"),
            (b"dial_state=", "prepared, reply ?"),
            (b"ms=", "Dial accepted"),
            (b"mode=", "State/T/M 1/2/?"),
            (b"[end]", "Partial"),
        ]:
            out = self.recovered(report(log[: log.index(before) + 2]))
            self.assertIn("Partial", out)
            self.assertIn(expected, out)
        out = self.recovered(report(log))
        self.assertIn("State/T/M 3/2/4", out)
        self.assertIn("IP+LTE 1  Talk 1", out)
        self.assertIn("End 1  Why 145", out)

    def test_code_and_reason(self):
        t = ip(Current(), MAXIMUM)
        t.rows = []
        t.response = REJECT
        log = self.run_call(t, 2)
        self.assertNotIn(END, t.trace)
        out = self.recovered(report(log))
        self.assertIn("Dial rejected Q14", out)
        self.assertIn("ms 0  Why 145", out)
        self.assertIn("End 0  Why ?", out)

    def test_cannot_redial_or_dial_without_local_record(self):
        past = self.run_call(ip(Current()), 0)
        for case in [
            "decline",
            "no-end",
            "stale",
            "no-file",
            "write-fail",
            "too-early",
            "leave",
        ]:
            with self.subTest(case=case):
                t = ip(Current(case))
                t.history = [report(past)]
                t.open_keypad = True
                t.execute()
                self.assertNotIn(DIAL, t.trace)
                if case in ("no-file", "write-fail"):
                    self.assertIn("Gate report", t.msg)

    def test_end_controls(self):
        t = ip(Current())
        t.rows = []
        t.after = snapshot(row(1))
        log = self.run_call(t, 3)
        self.assertEqual(t.end_at, 15000)
        self.assertIn("Stop timer", self.recovered(report(log)))
        t = ip(Tap())
        t.open_keypad = True
        t.interleave()
        self.assertEqual(t.trace.count(END), 1)
        self.assertIn("Stop UI", self.recovered(report(bytes(t.log))))

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_925_client(self):
        t = ip(Original())
        self.run_call(t, 0)
        self.assertEqual([(sid, msg) for sid, msg, _ in t.frames], t.trace)

    @unittest.skipUnless(
        all(p.is_file() for p in (S4, S800, CLIENT4, CLIENT8)), "Prepare both RILs"
    )
    def test_change_one_field(self):
        for path, dll in [(S4, CLIENT4), (S800, CLIENT8)]:
            radio = Radio(dll)
            size, encode = codec(path, 32, 0)
            for digits in ("5550123", US, MAXIMUM):
                old = dial(digits)
                body = ip(Current(), digits).expected_bodies[DIAL]
                self.assertEqual(
                    [(x, y) for x, y in zip(old, body, strict=True) if x != y], [(0, 2)]
                )
                self.assertEqual(encode(radio.decode(9, 0, 32, body, size)), body)
