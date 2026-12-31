"""0.17 ARM UI, overlapped completions and optional original 925 IPC handlers.

Only synthetic packets. Trap local notifications and outgoing router control
records before delivery. No modem, carrier, phone or Windows kernel runs here.
"""

import struct
import unittest

from test_arm import word
from test_catalog import IPC
from test_directory import BASE, CTX, I_PATH, IN, OUT, SP, Ipc
from test_host import PORT, Host
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_R10,
)

DCM, DATA, ADD, REMOVE = 770, 0x122017, 0x12200C, 0x122010
NAME = word(DCM) + word(1)
REQUEST = word(DCM) + bytes(8) + word(8)
BODY = b"\x01\x07\x00PRIVATE"


def packet(node=0, flag=0, code=32, length=None):
    if length is None:
        length = len(BODY)
    return struct.pack("<IIBHHH", node, 49111, flag, 56789, code, length) + BODY


class Router(Ipc):
    """Real RM-892 local name table and control construction, modeled peers."""

    def __init__(self):
        super().__init__([])
        self.put(BASE + 0x7BE0, 1)  # QCIPC_ROUTER ProcessorID in the 925 SG SYSTEM hive
        self.local = []
        self.remote = []
        for hook in (0x3C98, 0x1CFC):
            self.u.hook_add(
                UC_HOOK_CODE, self.observe, begin=BASE + hook, end=BASE + hook
            )

    def observe(self, u, pc, size, data):
        if pc == BASE + 0x1CFC:
            self.remote.append(
                struct.unpack("<5I", u.mem_read(u.reg_read(UC_ARM_REG_R0), 20))
            )
        else:
            record = struct.unpack("<4I", u.mem_read(u.reg_read(UC_ARM_REG_R1), 16))
            self.local.append((u.reg_read(UC_ARM_REG_R0), *record))
        u.reg_write(UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def change(self, code, record, port=PORT):
        self.prepare(record, 0)
        self.put(CTX + 4, CTX + 0x100)
        self.put(CTX + 0x100, port)
        self.run(
            0x9C9A,
            0x9FEC,
            {
                UC_ARM_REG_R1: code,
                UC_ARM_REG_R6: CTX,
                UC_ARM_REG_R7: IN,
                UC_ARM_REG_R10: len(record),
            },
        )
        return self.completed

    def receive(self, wire):
        # A synthetic sender and single packet segment, with a pending data
        # notification and no pending ReadFile. Run both stock completions.
        n = len(wire) - 8
        self.prepare(wire, len(wire))
        seg = CTX + 0x200
        self.put(seg + 8, IN + 8)
        self.put(seg + 12, n)
        self.put(seg + 24, IN + 8)
        self.put(SP + 0xC, IN)
        self.put(SP + 0x10, 123)
        self.put(SP + 0x60, n)
        self.run(
            0x1118,
            0x11EE,
            {
                UC_ARM_REG_R4: BASE + 0x71C0,
                UC_ARM_REG_R5: CTX,
                UC_ARM_REG_R9: seg,
                UC_ARM_REG_R10: BASE + 0x7890,
            },
        )
        assert self.completed == (0, len(wire))
        self.completed = None
        self.run(
            0x99D4,
            0x9AC0,
            {
                UC_ARM_REG_R4: CTX,
                UC_ARM_REG_R6: len(wire),
                UC_ARM_REG_R7: OUT,
                UC_ARM_REG_R8: BASE + 0x7890,
                UC_ARM_REG_R9: BASE + 0x71C0,
            },
        )
        assert self.completed == (0, len(wire))
        return bytes(self.u.mem_read(OUT, len(wire)))


class Watch(Host):
    variant = "Watch"

    def __init__(self, case="idle", wire=None, router=None):
        super().__init__(case)
        self.wire = wire
        self.router = router
        self.labels = {}
        self.buttons = []
        self.config = []
        self.published = False
        self.elapsed = 0
        self.buffer = None
        self.results = {}

    def ui(self, name, a, b, c, d):
        if name == "UICommand.6":
            cmd = self.obj("Command")
            self.labels[cmd] = self.string(b)
            self.put(c, cmd)
            return 0
        if name == "Dialog.8":
            self.put(b, self.obj("Commands"))
            return 0
        if name == "Commands.13":
            self.buttons.append(b)
            return 0
        if name in ("Dialog.10", "Dialog.12"):
            assert b == 0
            self.config.append(name)
            return 0
        if name == "Info.7" and self.case == "back":
            self.put(b, 2)
            return 0
        if name == "Operation.8":
            assert [self.labels[x] for x in self.buttons] == ["Cancel", "Start"]
            assert self.config == ["Dialog.10", "Dialog.12"]
            choice = self.buttons[int(self.case != "cancel")]
            if self.case == "null":
                choice = 0
            if self.case == "stranger":
                choice = self.obj("Command")
            if self.case == "ui-error":
                return 0x80004005
            self.put(b, choice)
            return 0
        if name == "Command.0":
            self.put(c, a)
            return 0
        return super().ui(name, a, b, c, d)

    def lookup(self, sid):
        if sid == 33:
            if self.case == "missing":
                return b"", 1168
            return struct.pack(
                "<6I",
                1,
                1,
                sid,
                2 if self.case == "v2" else 1,
                int(self.case == "different"),
                PORT,
            ), 0
        assert sid == DCM
        if self.router:
            return self.router.query(IPC, REQUEST, 136)
        n = self.directory.count(DCM)
        if (n == 1 and self.case == "unknown") or (
            n == 4 and self.case == "after-error"
        ):
            return b"", 5
        if self.case == "busy" or (self.case == "appeared" and n == 2):
            return struct.pack("<6I", 1, 1, sid, 3, 1, PORT + 1), 0
        if self.published:
            if self.case == "invisible":
                return b"", 1168
            return struct.pack(
                "<6I", 1, 1, sid, 1, 2 if self.case == "wrong-node" else 1, PORT
            ), 0
        return b"", 1168

    def queue(self, ov, ptr, event, n):
        assert self.get(ov + 16) == event and event in self.owned
        assert ov not in self.over and self.u.mem_read(ov, 16) == bytes(16)
        self.over[ov] = ptr
        self.results[ov] = n
        return self.fail(997)

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetTickCount":
            return 0x123ABCDE + self.elapsed
        if name in ("WriteFile", "FlushFileBuffers", "OutputDebugStringA"):
            assert 82 not in self.owned
        if name == "DeviceIoControl" and a == 81:
            assert (
                a in self.owned and b == IPC and d == 16 and p[1] == 136 and p[3] == 0
            )
            sid = self.get(c)
            assert self.u.mem_read(c, d) == word(sid) + bytes(8) + word(8)
            self.directory.append(sid)
            reply, e = self.lookup(sid)
            if e:
                return self.fail(e)
            self.u.mem_write(p[0], reply)
            self.put(p[2], len(reply))
            return 1
        if name == "DeviceIoControl" and b in (ADD, REMOVE):
            assert a == 82 and a in self.owned and p[:2] == [0, 0]
            assert self.controls == ([DATA] if b == ADD else [DATA, ADD])
            record = bytes(self.u.mem_read(c, d))
            assert record == NAME
            self.controls.append(b)
            if self.router:
                assert self.router.change(b, record) == (0, 8)
            if b == REMOVE and self.case == "stuck":
                return self.fail(5)
            self.published = b == ADD
            if self.case == "partial" and b == ADD:
                return self.fail(31)
            if self.case == "async":
                return self.queue(p[3], p[2], 84 if b == ADD else 86, 8)
            self.put(p[2], 8)
            return 1
        if name == "WaitForSingleObject" and a in range(83, 87):
            assert a in self.owned
            if a == 83 and not self.cancel:
                if b == 0:
                    assert self.case in (
                        "appeared",
                        "wrong-node",
                        "invisible",
                        "partial",
                    )
                    return 258
                assert b == 8000
                if self.wire is None or self.case == "late":
                    self.elapsed = 8000
                    return 258
            if a == 85 and self.case == "read-timeout" and not self.cancel:
                return 258
            assert b in (400, 500, 8000)
            return 0
        if name == "GetOverlappedResult":
            assert a == 82 and self.over[b] == c and d == 0 and b not in self.done
            self.done.append(b)
            if b in self.cancel and self.case != "late":
                return self.fail(996 if self.case == "hung" else 995)
            self.put(c, self.results.get(b, len(self.wire or b"")))
            return 1
        if name == "ReadFile":
            assert a == 82 and self.published and self.buffer is None
            assert 15 <= c <= 4096 and c == len(self.wire)
            self.buffer = b
            record = self.router.receive(self.wire) if self.router else self.wire
            assert record == self.wire
            self.u.mem_write(b, record)
            if self.case in ("async", "read-timeout"):
                return self.queue(p[0], d, 85, c)
            self.put(d, c - int(self.case == "short"))
            return 1
        if name == "CloseHandle" and 82 <= a <= 86:
            self.owned.remove(a)
            if a == 82 and self.case == "close-error":
                return self.fail(6)
            return 1
        assert name not in ("GetProcAddress", "LoadLibraryExW")
        return super().dispatch(name, a, b, c, d, p)


class WatchTests(unittest.TestCase):
    def check(self, t, exitcode=0):
        log = t.execute()
        self.assertEqual(t.exit, exitcode, t.msg)
        self.assertEqual(t.owned, {83} if t.case == "hung" else set())
        self.assertEqual(set(t.over), set(t.done))
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("may time out", t.dialogs[0])
        status = t.dialogs[1]
        self.assertLessEqual(len(status.splitlines()), 11)
        self.assertLessEqual(max(map(len, status.splitlines())), 30)
        if t.buffer is not None:
            self.assertEqual(t.u.mem_read(t.buffer, len(t.wire)), bytes(len(t.wire)))
        for private in ["PRIVATE", "49111", "56789", str(PORT)]:
            self.assertNotIn(private, log + t.msg + "".join(t.debug))
        if ADD in t.controls:
            self.assertEqual(t.controls, [DATA, ADD, REMOVE])
            self.assertEqual(t.directory[:3], [33, 770, 770])
            self.assertEqual(t.directory[-1], 770)
        return status

    def test_rm892_idle_screen(self):
        self.assertEqual(
            self.check(Watch()).splitlines(),
            [
                "IMSA 1   Node 0",
                "DCM before 0",
                "Publish OK",
                "During 1   Node 1",
                "Wait idle   Read -",
                "Peer0 ?   Req ?",
                "Msg dec ?   PDP ?",
                "Withdraw OK   Close OK",
                "DCM after 0",
                "Error 0   Exit 0",
            ],
        )

    def test_no_consent(self):
        for case in ("cancel", "back", "null", "stranger", "ui-error"):
            t = Watch(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(
                hasattr(t, "worker") or t.directory or t.owned or t.controls
            )

    def test_preflight(self):
        for case in (
            "missing",
            "different",
            "v2",
            "unknown",
            "busy",
            "appeared",
            "denied",
            "event",
            "instant",
            "unsupported",
        ):
            t = Watch(case)
            self.assertIn("Skipped publication.", self.check(t, 1))
            self.assertNotIn(ADD, t.controls)

    def test_first_packet(self):
        for case in ("normal", "async"):
            self.assertIn(
                "Peer0 1   Req 1\nMsg dec 32   PDP 1", self.check(Watch(case, packet()))
            )
        self.assertIn("Msg dec 34   PDP 0", self.check(Watch(wire=packet(code=34))))
        for wire in (packet(node=1), packet(flag=2), packet(flag=4)):
            self.assertIn("Msg dec ?   PDP ?", self.check(Watch(wire=wire)))

    def test_reject_bad_sizes(self):
        for wire in (b"", bytes(14), bytes(4097), packet(length=9)):
            self.assertIn("Read E13", self.check(Watch(wire=wire), 1))
        self.assertIn("Read E13", self.check(Watch("short", packet()), 1))

    def test_errors_and_races(self):
        for case, part in [
            ("wrong-node", "Node 2"),
            ("invisible", "During 0"),
            ("partial", "Publish E31"),
            ("hung", "Error 996"),
        ]:
            self.assertIn(part, self.check(Watch(case), 1))
        for case in ("after-error", "stuck", "close-error"):
            self.assertIn("Stop. Restart phone.", self.check(Watch(case), 1))
        self.assertIn("Wait late", self.check(Watch("late", packet()), 1))
        self.assertIn("Read E258", self.check(Watch("read-timeout", packet()), 1))

    @unittest.skipUnless(I_PATH.is_file(), "Prepare RM-892 IPC driver")
    def test_factory_directory(self):
        router = Router()
        for wire in (None, packet()):
            self.assertIn("DCM after 0", self.check(Watch(wire=wire, router=router)))
        self.assertEqual(router.local, [(n, DCM, 1, 1, PORT) for n in (1, 2, 1, 2)])
        self.assertEqual(router.remote, [(n, DCM, 1, 1, PORT) for n in (4, 5, 4, 5)])
        self.assertEqual(router.change(ADD, NAME), (0, 8))
        self.assertNotEqual(router.change(REMOVE, NAME, PORT + 1)[0], 0)
        self.assertEqual(
            router.query(IPC, REQUEST, 136),
            (struct.pack("<6I", 1, 1, DCM, 1, 1, PORT), 0),
        )
        self.assertEqual(router.change(REMOVE, NAME), (0, 8))
        self.assertEqual(router.query(IPC, REQUEST, 136), (b"", 1168))
