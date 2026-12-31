"""ARM app 0.8, synthetic CM sessions and IPC completions, no real handles."""

import struct
import unittest

from test_arm import Phone
from test_catalog import IPC
from test_directory import CTX, I_PATH, Ipc
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2, UC_ARM_REG_R6

WAITS = [0x12201B, 0x122017]
NAMES = ["Internet", "IMS-probe.invalid-v4", "IMS-ims-v4", "IMS-ims-v6"]
EXPORTS = [
    "CmApiInit",
    "CmApiDeinit",
    "CmCreateSession",
    "CmSetRequirements",
    "CmGetFirstCandidateConnection",
    "CmCloseSession",
]
DIRECTORY = [33, 770, 40]
PORT = 47891


class Host(Phone):
    variant = "Host"

    def __init__(self, case="normal", app=True, driver=None):
        super().__init__(case, app)
        self.driver = driver
        self.owned = set()
        self.over = {}
        self.cancel = []
        self.done = []
        self.controls = []
        self.directory = []
        self.symbols = []
        self.queries = []
        self.sessions = []
        self.active = None
        self.initialized = False
        self.last = 5
        self.serial = 0

    def fail(self, code, value=0):
        self.last = code
        return value

    def new(self, handle):
        assert handle not in self.owned
        self.owned.add(handle)
        return handle

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetLastError":
            return self.last
        if name == "CreateFileW" and self.string(a) == r"\\.\IPC":
            assert c == 3 and d == 0 and p[0] == 3 and p[2] == 0
            if b == 0x80000000:
                assert p[1] == 128
                return self.new(81)
            assert b == 0xC0000000 and p[1] == 0x40000000
            if self.case == "denied":
                return self.fail(5, -1)
            return self.new(82)
        if name == "CreateEventW":
            assert (a, b, c, d) == (0, 1, 0, 0)
            self.serial += 1
            if self.case == "event" and self.serial == 1:
                return self.fail(8)
            return self.new(82 + self.serial)
        if name == "DeviceIoControl":
            assert a in self.owned
            if a == 81:
                assert b == IPC and d == 16 and p[1] == 136 and p[3] == 0
                sid = self.get(c)
                req = bytes(self.u.mem_read(c, d))
                assert req == struct.pack("<4I", sid, 0, 0, 8)
                self.directory.append(sid)
                if self.driver:
                    reply, err = self.driver.query(b, req, 136)
                    if err:
                        return self.fail(err)
                elif sid == 33 and self.case != "missing":
                    reply = struct.pack("<6I", 1, 1, sid, 1, 0, PORT)
                else:
                    return self.fail(1168)
                self.put(p[2], len(reply))
                self.u.mem_write(p[0], reply)
                return 1
            assert a == 82 and b in WAITS and c == d == p[0] == p[1] == 0
            ov = p[3]
            assert self.get(ov + 16) in self.owned and ov not in self.over
            assert self.u.mem_read(ov, 16) == bytes(16)
            self.controls.append(b)
            if self.driver:
                self.driver.arm(b)
            if self.case == "instant":
                return 1
            if self.case == "unsupported" and b == WAITS[1]:
                return self.fail(1)
            self.over[ov] = p[2]
            return self.fail(997)
        if name == "CancelIoEx":
            assert a == 82 and b in self.over and b not in self.cancel
            self.cancel.append(b)
            return self.fail(1168) if self.case == "race" else 1
        if name == "WaitForSingleObject" and a in (83, 84):
            assert b == 1500 and a in self.owned
            return 258 if self.case == "timeout" else 0
        if name == "GetOverlappedResult":
            assert a == 82 and b in self.cancel and b not in self.done
            assert self.over[b] == c and d == 0
            self.done.append(b)
            if self.case == "race":
                return 1
            if self.case == "timeout":
                return self.fail(996)
            return self.fail(995)
        if name == "CloseHandle" and 81 <= a <= 84:
            assert a in self.owned
            self.owned.remove(a)
            return 1
        if name == "LoadLibraryExW":
            assert not self.owned - {83, 84}
            assert self.string(a) == r"C:\Windows\System32\CmNet.dll" and b == c == 0
            return self.fail(5) if self.case == "load" else 35
        if name == "GetProcAddress":
            fn = self.string(b, False)
            assert a == 35 and fn in EXPORTS
            self.symbols.append(fn)
            if fn == "CmCloseSession" and self.case == "export":
                return self.fail(127)
            return self.trap(fn)
        if name == "CmApiInit":
            assert self.symbols == EXPORTS and not self.initialized
            self.initialized = self.case != "init"
            return int(self.initialized)
        if name == "CmCreateSession":
            assert self.initialized and self.active is None
            if self.case == "create":
                return self.fail(5)
            self.active = 141 + len(self.sessions)
            self.sessions.append(self.active)
            return self.active
        if name == "CmSetRequirements":
            assert self.initialized and a == self.active and c == 20
            assert struct.unpack("<5I", self.u.mem_read(b, 20)) == (4, 1, 3, 2, 1)
            return 13006 if self.case == "requirements" else 0
        if name == "CmGetFirstCandidateConnection":
            assert a == self.active and c == 0 and self.get(d) == 0
            label = self.string(b)
            assert label == NAMES[len(self.queries)]
            self.queries.append(label)
            if self.case == "phone08":
                self.put(d, 919191 + len(self.queries))
                return 0
            if label == NAMES[1] and self.case != "fallback":
                self.put(d, 919191)  # ignore non-null output on error
                return 13012
            if label == NAMES[3]:
                return 0
            self.put(d, 919191)
            return 0
        if name == "CmCloseSession":
            assert self.initialized and self.active == a
            self.active = None
            return 13002 if self.case == "close" else 0
        if name == "CmApiDeinit":
            assert self.initialized and self.active is None
            self.initialized = False
            return 0
        assert not name.startswith(("Cm", "qmi_")) and name != "ReadFile"
        if name in ("WriteFile", "FlushFileBuffers"):
            assert a == 42
        return super().dispatch(name, a, b, c, d, p)


class Queues(Ipc):
    """Real 925 command dispatch up to WDF queueing. Model OS cancellation."""

    def __init__(self):
        super().__init__(
            [(33, 1, 0, PORT), (40, 0x302, 1, PORT + 1), (770, 0x103, 1, PORT + 2)]
        )
        self.install(0x71C0 + 0x464, "forward")
        self.queue = []

    def stub(self, u, pc, size, unused):
        if self.stubs[pc] == "forward":
            self.queue.append(u.reg_read(UC_ARM_REG_R2))
            u.reg_write(UC_ARM_REG_R0, 0)
            return
        super().stub(u, pc, size, unused)

    def arm(self, code):
        self.prepare(b"", 0)
        self.put(CTX + 0x64, 101)
        self.put(CTX + 0x68, 102)
        self.run(0x9C9A, 0x9FEC, {UC_ARM_REG_R1: code, UC_ARM_REG_R6: CTX})
        assert self.completed is None


class HostTests(unittest.TestCase):
    def checked(self, p, exit_code):
        log = p.execute()
        self.assertEqual(p.exit, exit_code)
        self.assertEqual(p.directory, DIRECTORY)
        self.assertEqual(p.done, list(p.over))
        self.assertEqual(p.cancel, p.done)
        self.assertFalse(p.initialized)
        self.assertIsNone(p.active)
        self.assertEqual(p.owned, {83, 84} if p.case == "timeout" else set())
        if p.app:
            self.assertEqual(len(p.dialogs), 1)
            self.assertEqual(len(p.msg.splitlines()), 12)
            self.assertLessEqual(max(map(len, p.msg.splitlines())), 28)
        for field in [
            "919191",
            str(PORT),
            "probe.invalid",
            "ActivateCellularConnection",
        ]:
            self.assertNotIn(field, log + p.msg + "".join(p.debug))

    def test_rm892_screen(self):
        p = Host("phone08")
        self.checked(p, 0)
        self.assertEqual(p.queries, NAMES)
        self.assertEqual(
            p.msg.splitlines(),
            [
                "IPC any version",
                "IMSA   v1  N0",
                "DCM   -",
                "RTP   -",
                "IPC open  OK",
                "Event wait  cancelled",
                "Data wait  cancelled",
                "CM OK   Exit 0",
                "Internet  handle",
                "Dummy  handle",
                "IMS-ims-v4  handle",
                "IMS-ims-v6  handle",
            ],
        )

    def test_default(self):
        for app in (False, True):
            p = Host(app=app)
            self.checked(p, 0)
            self.assertEqual(p.queries, NAMES)
            self.assertEqual(p.controls, WAITS)
            self.assertEqual(len(p.sessions), 4)
            if app:
                self.assertEqual(
                    p.msg.splitlines(),
                    [
                        "IPC any version",
                        "IMSA   v1  N0",
                        "DCM   -",
                        "RTP   -",
                        "IPC open  OK",
                        "Event wait  cancelled",
                        "Data wait  cancelled",
                        "CM OK   Exit 0",
                        "Internet  handle",
                        "Dummy  C13012",
                        "IMS-ims-v4  handle",
                        "IMS-ims-v6  no handle",
                    ],
                )

    def test_failures_and_races(self):
        for case, rc, field in [
            ("missing", 1, "IMSA   -"),
            ("denied", 1, "IPC open  E5"),
            ("event", 1, "Event wait  E8"),
            ("unsupported", 1, "Data wait  E1"),
            ("instant", 0, "Data wait  ready"),
            ("race", 0, "Event wait  ready"),
            ("timeout", 1, "Data wait  E996"),
            ("load", 1, "CM E5"),
            ("export", 1, "CM E127"),
            ("init", 1, "CM init failed"),
            ("create", 1, "Internet  E5"),
            ("requirements", 1, "Internet  R13006"),
            ("close", 1, "X13002"),
            ("fallback", 0, "Dummy  handle"),
            ("no-file", 15, "Exit 15"),
        ]:
            with self.subTest(case=case):
                p = Host(case)
                self.checked(p, rc)
                self.assertIn(field, p.msg)
                if case in ("requirements", "create", "export", "load", "init"):
                    self.assertEqual(p.queries, [])
                elif case == "close":
                    self.assertEqual(p.queries, ["Internet"])
                else:
                    self.assertEqual(p.queries, NAMES)

    @unittest.skipUnless(I_PATH.is_file(), "Prepare RM-892 IPC driver")
    def test_driver(self):
        driver = Queues()
        p = Host(driver=driver)
        self.checked(p, 0)
        self.assertEqual(driver.queue, [102, 101])
        self.assertIn("DCM   v3  N1", p.msg)
        self.assertIn("RTP   v2  N1", p.msg)
