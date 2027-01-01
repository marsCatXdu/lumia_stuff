"""Readback and bind-order controls. All Winsock and IP snapshots are simulated."""

import unittest

import test_host_path as previous
from test_arm import word
from test_host_path import ADDRESS, DLL, IT, LIB, LOWER, Q_PATH, RT, ST, UT
from test_status import error

IPT = IT + 0x5000


def row(j):
    return IPT + 8 + 168 * j


class PriorResult(previous.Sim):
    # Several different OS behaviours lead to the same 0.32 E13 screen.
    def dispatch(self, name, a, b, c, d, p):
        if name == "GetLastError" and self.driver_calls == ["open"]:
            return 570
        rc = super().dispatch(name, a, b, c, d, p)
        if name == "getsockopt":
            val = {"host": self.selected[-1], "zero": 0, "other": 890}[self.mode]
            self.put(d, val)
        return rc


class Order:
    variant = "SocketOrder"

    def __init__(self, *args):
        super().__init__(*args)
        self.new = []
        self.options = {}
        self.turns = []
        self.put(IPT, 4)
        for j, idx in enumerate(LOWER[::-1]):
            self.put(row(j), 2)
            self.put(row(j) + 8, idx * 10)
            self.put(row(j) + 16, idx)
            self.put(row(j) + 156, int(idx == 55))

    def dispatch(self, name, a, b, c, d, p):
        assert name not in ("DeviceIoControl", "ConvertInterfaceGuidToLuid")
        if name == "CreateFileW":
            assert b != 0xC0000000
        if (
            name == "GetProcAddress"
            and a == LIB
            and self.string(b, False) == "GetIpInterfaceTable"
        ):
            return 0 if self.case == "no-v4" else self.trap("GetIpInterfaceTable")
        if name == "GetIpInterfaceTable":
            assert a == 2
            if self.case == "table-error":
                return 5
            if self.case == "table-null":
                return 0
            self.tables.append(IPT)
            self.put(b, IPT)
            return 0
        if name not in ("socket", "setsockopt", "getsockopt", "bind", "getsockname"):
            return super().dispatch(name, a, b, c, d, p)
        self.ws.append(name)
        assert self.start
        if name == "socket":
            assert (a, b, c) == (2, 2, 17) and not self.sockets
            h = 1000 + len(self.new)
            self.new.append(h)
            if self.case == f"open-{h}":
                return -1
            self.sockets.add(h)
            return h
        assert a in self.sockets
        if name == "bind":
            assert a not in self.bound and c == 16
            ip = ADDRESS if a == 1000 else bytes(4)
            assert self.u.mem_read(b, c) == word(2) + ip + bytes(8)
            if self.case == f"bind-{a}":
                return -1
            self.bound.append(a)
            return 0
        if name == "getsockname":
            assert a in self.bound and a == 1000 and self.get(c) == 16
            ip = bytes(4) if self.case == "wrong-local" else ADDRESS
            self.u.mem_write(b, b"\2\0\xc2\x55" + ip + bytes(8))
            return 0
        assert (b, c) == (0, 31)
        if name == "setsockopt":
            assert p[0] == 4
            idx = int.from_bytes(self.u.mem_read(d, 4), "big")
            self.selected.append(idx)
            self.turns.append((a, a in self.bound, idx))
            if self.case == f"set-{a}-{idx}":
                return -1
            self.options[a] = idx
            return 0
        assert a in self.options and self.get(p[0]) == 4
        idx = self.options[a]
        if self.case == f"get-{a}-{int(a in self.bound)}":
            return -1
        if self.case == "short-get":
            self.put(p[0], 2)
        if self.case == "stays" and a == 1002:
            idx = 55
        if self.case == "other":
            idx = 12345
        if self.case == "zero" or (self.case == "deferred" and a not in self.bound):
            idx = 0
        endian = (
            "little"
            if self.case == "host" or (self.case == "mixed" and idx == 42)
            else "big"
        )
        self.u.mem_write(d, idx.to_bytes(4, endian))
        return 0


class Sim(Order, previous.Sim):
    pass


class Original(Order, previous.Original):
    pass


class SocketOrderTests(unittest.TestCase):
    def check(self, t, rc=0):
        screen = previous.PathTests.check(self, t, rc)
        self.assertFalse(t.driver_calls)
        if t.turns:
            self.assertTrue(all(i in (42, 55, 62, 63) for _, _, i in t.turns))
            self.assertNotIn("12345", screen)
        self.assertFalse(
            any(n in t.ws for n in ("send", "sendto", "connect", "recv", "recvfrom"))
        )
        return screen

    def test_032_is_ambiguous(self):
        for mode in ("host", "zero", "other"):
            t = PriorResult("access-wwan")
            t.mode = mode
            self.assertEqual(
                previous.PathTests.check(self, t, 2).splitlines(),
                [
                    "Host path  Exit 2",
                    "WDS OK  P1 OK",
                    "IP tables OK",
                    "Pairs 4  Idle 3",
                    "WWAN E570  N 0",
                    "Mapped 0  Live 0",
                    "UDP P1 IF E13",
                    "P1 bind OK",
                    "Spare IF E13",
                    "Close OK  Rel 4/4",
                ],
            )

    def success(self, t, early, late):
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "Socket IF  Exit 0",
                "WDS OK  P1 OK",
                "IP OK  Pairs 4/3",
                "v4 OK  Map/up 4/1  I1",
                "Pre  Bind  Post",
                f"P1  {early}  OK  {late}",
                f"Idle  {early}  OK  {late}",
                "Bind first OK",
                f"P1/I/P1  {late}/{late}/{late}",
                "Close OK  Rel 4/4",
            ],
        )
        self.assertEqual(t.bound, [1000, 1001, 1002])
        self.assertEqual(
            t.turns,
            [
                (1000, False, 55),
                (1001, False, 42),
                (1002, True, 55),
                (1002, True, 42),
                (1002, True, 55),
            ],
        )
        self.assertEqual([x[3] for x in t.trace], [0x22] * 4 + [0x2D])

    def test_orders(self):
        for case, pre, post in (
            ("normal", "N", "N"),
            ("host", "H", "H"),
            ("deferred", "Z", "N"),
        ):
            self.success(Sim(case), pre, post)

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare RM-892 inputs")
    def test_original_client(self):
        self.success(Original(), "N", "N")

    def test_opt_in_and_loader(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.driver_calls or t.opened or t.ws)
        for case, rc in (("denied", 10), ("export", 11)):
            s = self.check(Sim(case), rc)
            self.assertIn("QMI loader E5", s)
            self.assertNotIn("OK", s)

    def test_incomplete_readback(self):
        for case, s in [
            ("zero", "P1/I/P1  Z/Z/Z"),
            ("other", "P1/I/P1  X/X/X"),
            ("stays", "P1/I/P1  N/X/N"),
            ("mixed", "P1/I/P1  N/H/N"),
            ("short-get", "P1/I/P1  L2/L2/L2"),
            ("wrong-local", "P1  N  E13  -"),
        ]:
            self.assertIn(s, self.check(Sim(case), 2))

    def test_stage_errors(self):
        for case, rc, line in [
            ("no-ws2", 2, "Winsock E126"),
            ("missing-bind", 2, "Winsock E127"),
            ("startup", 2, "Winsock E10091"),
            ("open-1000", 2, "P1  O10013  -  -"),
            ("open-1001", 2, "Idle  O10013  -  -"),
            ("open-1002", 2, "P1/I/P1  O10013/-/-"),
            ("set-1000-55", 2, "P1  S10013  OK  -"),
            ("set-1001-42", 2, "Idle  S10013  OK  -"),
            ("set-1002-42", 2, "P1/I/P1  N/S10013/N"),
            ("get-1000-0", 0, "P1  G10013  OK  N"),
            ("get-1000-1", 2, "P1  N  OK  G10013"),
            ("get-1001-1", 2, "Idle  N  OK  G10013"),
            ("get-1002-1", 2, "P1/I/P1  G10013/G10013/G10013"),
            ("bind-1000", 2, "P1  N  E10013  -"),
            ("bind-1001", 2, "Idle  N  E10013  -"),
            ("bind-1002", 2, "Bind first E10013"),
            ("close-socket", 4, "Close E10013"),
            ("cleanup", 4, "Close E10013"),
        ]:
            self.assertIn(line, self.check(Sim(case), rc), case)

    def test_missing_or_inconsistent_v4(self):
        for case, line in [
            ("no-v4", "v4 E127"),
            ("table-null", "v4 E13"),
            ("table-error", "v4 E5"),
        ]:
            self.assertIn(line, self.check(Sim(case), 3))
        for addr, n, line in [
            (IPT, 2, "Map/up 2/0  I0"),
            (IPT, 3, "Map/up 3/1  I0"),
            (IPT, 4097, "v4 E13"),
            (row(3), 23, "v4 E13"),
            (row(3) + 8, 999, "v4 E13"),
            (row(3) + 16, 999, "v4 E13"),
            (row(3) + 156, 3, "v4 E13"),
            (row(3) + 156, 1, "Map/up 4/2  I1"),
            (row(2) + 156, 0, "Map/up 4/0  I1"),
        ]:
            t = Sim()
            t.put(addr, n)
            self.assertIn(line, self.check(t, 3))
            self.assertEqual(t.selected, [55, 42, 55, 42, 55])
        t = Sim()
        t.u.mem_write(row(1), bytes(t.u.mem_read(row(0), 168)))
        self.assertIn("v4 E13", self.check(t, 3))
        t = Sim()
        t.put(row(2) + 156, 0)
        t.put(row(3) + 156, 1)
        self.assertIn("Map/up 4/1  I1", self.check(t, 3))

    def test_higher_layer(self):
        t = Sim()
        t.put(RT + 8 + 208, 630)
        t.put(RT + 16 + 208, 63)
        t.put(UT + 8 + 32, 630)
        t.put(UT + 8 + 40, 63)
        for j, idx in enumerate([65, 64, 63, 62]):
            t.put(row(j) + 8, idx * 10)
            t.put(row(j) + 16, idx)
        self.check(t)
        self.assertEqual(t.selected, [63, 62, 63, 62, 63])

    def test_no_primary_no_sockets(self):
        for case in (
            "no-stack",
            "stack-null",
            "no-ip",
            "route-error",
            "access",
            "short",
            "duplicate",
        ):
            t = Sim(case)
            self.check(t, 1)
            self.assertFalse(t.ws)
        t = Sim()
        t.scenario[1, 19, 0x2D] = error(15)
        self.assertIn("WDS Q15", self.check(t, 1))
        self.assertFalse(t.ws)
        t = Sim()
        t.runtime_address = ADDRESS[::-1]
        self.assertIn("P1 E1168", self.check(t, 1))
        self.assertFalse(t.ws)

    def test_ambiguous_topology(self):
        for addr, n in [
            (ST, 2),
            (ST + 4, 63),
            (IT + 8 + 1352 + 1156, 1),
            (RT + 8 + 104 + 76, 300),
        ]:
            t = Sim()
            t.put(addr, n)
            self.assertIn("Idle  -  -  -", self.check(t, 2))
            self.assertEqual(t.selected, [55, 55])
            self.assertNotIn(IPT, t.tables)
