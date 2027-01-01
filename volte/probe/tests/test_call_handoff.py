"""Interleave the actual 0.35 UI and worker on independent emulator stacks.

No Windows scheduler is modeled. A forced switch at the first polling
sleep exercises the atomic Ready / Results handshake in both directions.
"""

import unittest

from test_arm import STACK, STOP
from test_call_watch import CALL, EMPTY, END, Sim
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0


class Handoff(Sim):
    def __init__(self, action):
        super().__init__([EMPTY, CALL, END])
        self.chosen = action
        self.worker_sleep = 0
        self.uiwait = 0

    def dispatch(self, name, a, b, c, d, p):
        if name == "Sleep" and a == 500:
            self.worker_sleep += 1
            if self.worker_sleep == 1:
                self.u.emu_stop()
        if name == "WaitForSingleObject":
            self.uiwait += 1
            if self.uiwait == 1:
                return 258
            assert self.uiwait == 2
            self.u.emu_stop()
            return 0
        if name == "Info.7" and len(self.titles) == 2 and self.chosen == "dismiss":
            self.put(b, 2)
            return 0
        if name == "Operation.8" and len(self.titles) == 2:
            self.put(b, self.buttons[2 if self.chosen == "wait" else 3])
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def resume_thread(self, ctx, rc):
        self.u.context_restore(ctx)
        self.u.reg_write(UC_ARM_REG_R0, rc)
        self.u.emu_start(self.u.reg_read(UC_ARM_REG_LR), STOP, count=1500000)
        return self.u.context_save()

    def check(self):
        self.invoke(self.entry)
        core = self.u.context_save()
        out = 0x7001F000
        self.invoke(self.get(self.get(self.source) + 24), self.source, out)
        view = self.get(out)

        def view_method(n, *args):
            return self.invoke(self.get(self.get(view) + 4 * n), view, *args)

        view_method(6, 0)
        view_method(7, self.obj("Window"))
        view_method(8, 0)
        view_method(9)
        # Simulate CreateThread, then pause at the first worker sleep.
        ui = self.u.context_save()
        self.invoke(*self.worker, stack=STACK - 0x8000)
        assert self.worker_sleep == 1
        worker = self.u.context_save()
        # Dispatch Ready and a user choice before the next poll.
        ui = self.resume_thread(ui, 43)
        assert (
            self.titles == ["Call watch 0.35", "Ready - 45 seconds"]
            and self.uiwait == 2
        )
        assert not self.released
        # Finish the worker, signal the UI wait and read the final screen.
        self.resume_thread(worker, 0)
        assert self.u.reg_read(
            UC_ARM_REG_PC
        ) == STOP and self.opens == self.released == [9]
        self.resume_thread(ui, 0)
        assert self.u.reg_read(UC_ARM_REG_PC) == STOP
        view_method(10)
        self.resume_thread(core, 0)
        assert self.exit == 0
        assert len(self.requests) == (2 if self.chosen == "results" else 5)
        assert "IP voice on LTE" in self.dialogs[-1]
        assert ("Why 52" in self.dialogs[-1]) == (self.chosen != "results")


class HandoffTests(unittest.TestCase):
    def test_only_results_shortens_watch(self):
        for action in ("results", "wait", "dismiss"):
            with self.subTest(action=action):
                Handoff(action).check()
