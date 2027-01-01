"""0.32 app with memory-only IP tables, WDS, WWAN list and Winsock.

Only the explicit local calls modeled below are allowed. No packet I/O.
"""

import unittest

import test_session as prior
from test_arm import tlv, word
from test_directory import Q_PATH
from test_links import IT, LIB, RT
from test_status import error
from test_stock import DLL
from test_transport import ST
from test_wwan_list import DRIVER, GET_LIST, IDS, devices, serialize, table

UT, SOCKETS, DEVICE = IT + 0x7000, 0x9100, 91
ADDRESS = bytes([192, 0, 2, 56])
WS2 = r"C:\Windows\System32\WS2_32.DLL"
LOCAL = ["WSAStartup", "WSACleanup", "WSAGetLastError", "socket", "closesocket", "setsockopt", "getsockopt", "bind", "getsockname"]
LOWER = [42, 55, 57, 61]


class Host:
    variant = "HostPath"

    def __init__(self, *args):
        super().__init__(*args)
        self.names = table(devices(IDS[::-1]))
        self.list_buffer = None
        self.driver_calls = []
        self.ws = []
        self.sockets = set()
        self.selected = []
        self.bound = []
        self.start = False
        self.runtime_address = ADDRESS
        # Four disjoint two-row stacks from the older fixture. P1 is the
        # second pair, 63 -> 55. The first unused lower member is 42.
        self.put(RT, 3)
        self.put(RT + 8 + 104 + 76, 0)  # expired route on a down row
        for j, key in enumerate(IDS):
            self.u.mem_write(IT + 8 + (1 + j) * 1352 + 12, key.bytes_le)
        self.put(UT, 1)
        r = UT + 8
        self.put(r, 2)
        self.u.mem_write(r + 4, ADDRESS)
        self.put(r + 32, 550)
        self.put(r + 40, 55)
        self.put(r + 52, 300)
        self.put(r + 64, 4)

    def payload(self, h, sid, i, msg):
        assert sid == 1 and msg in (0x22, 0x2D)
        if msg == 0x2D:
            return tlv(16, word(0x19D01))
        return super().payload(h, sid, i, msg)

    def answer(self, h, sid, i, msg):
        reply = super().answer(h, sid, i, msg)
        if msg == 0x2D and reply == prior.ACTIVE:
            return reply + tlv(0x1E, self.runtime_address[::-1])
        return reply

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == LIB:
            sym = self.string(b, False)
            if sym in ("GetUnicastIpAddressTable", "ConvertInterfaceGuidToLuid"):
                return self.trap(sym)
        if name == "GetUnicastIpAddressTable":
            assert a == 2
            self.tables.append(UT)
            self.put(b, UT)
            return 0
        if name == "ConvertInterfaceGuidToLuid":
            raw = bytes(self.u.mem_read(a, 16))
            j = [x.bytes_le for x in IDS].index(raw)
            if self.case == "bad-luid":
                return 1168
            self.u.mem_write(b, word(LOWER[j] * 10) + word(0))
            return 0
        if name == "CreateFileW" and b == 0xC0000000:
            assert self.string(a) == r"\\.\WwanProt"
            assert (c, d, p[:3]) == (3, 0, [3, 128, 0])
            self.driver_calls.append("open")
            return -1 if self.case == "access-wwan" else DEVICE
        if name == "GetLastError":
            return 5
        if name == "DeviceIoControl":
            assert (a, b, c, d) == (DEVICE, GET_LIST, 0, 0)
            assert p[1] == 16384 and not p[3] and self.driver_calls == ["open"]
            self.driver_calls.append("list")
            self.list_buffer = p[0]
            self.u.mem_write(p[0], self.names)
            self.put(p[2], 16385 if self.case == "too-large" else len(self.names))
            return int(self.case != "list-io")
        if name == "CloseHandle" and a == DEVICE:
            self.driver_calls.append("close")
            return int(self.case != "close-wwan")
        if name == "WriteFile":
            assert a == 42  # LocalState only
        if name == "LoadLibraryExW" and self.string(a) == WS2:
            return 0 if self.case == "no-ws2" else SOCKETS
        if name == "GetProcAddress" and a == SOCKETS:
            sym = self.string(b, False)
            assert sym in LOCAL
            return (
                0 if self.case == "missing-bind" and sym == "bind" else self.trap(sym)
            )
        if name not in LOCAL:
            return super().dispatch(name, a, b, c, d, p)
        self.ws.append(name)
        if name == "WSAGetLastError":
            return 10013
        if name == "WSAStartup":
            assert a == 0x202 and not self.start
            self.start = self.case != "startup"
            return 0 if self.start else 10091
        assert self.start
        if name == "WSACleanup":
            assert not self.sockets
            self.start = False
            return -1 if self.case == "cleanup" else 0
        if name == "socket":
            assert (a, b, c) == (2, 2, 17) and not self.sockets
            if self.case == "denied-socket":
                return -1
            h = 1000 + len(self.selected)
            self.sockets.add(h)
            return h
        assert a in self.sockets
        if name == "closesocket":
            self.sockets.remove(a)
            return -1 if self.case == "close-socket" else 0
        if name in ("setsockopt", "getsockopt"):
            assert (b, c) == (0, 31)
            if name == "setsockopt":
                assert p[0] == 4
                idx = int.from_bytes(self.u.mem_read(d, 4), "big")
                self.selected.append(idx)
                return -1 if self.case == f"set-{idx}" else 0
            assert self.get(p[0]) == 4
            idx = self.selected[-1]
            self.u.mem_write(d, idx.to_bytes(4, "big"))
            if self.case == "wrong-readback":
                self.put(d, 1234)
            return -1 if self.case == f"get-{idx}" else 0
        if name == "bind":
            assert c == 16 and not self.bound and a == 1000
            assert self.u.mem_read(b, c) == word(2) + ADDRESS + bytes(8)
            self.bound.append(a)
            return -1 if self.case == "bind-fail" else 0
        assert name == "getsockname" and a in self.bound and self.get(c) == 16
        self.u.mem_write(b, b"\2\0\xc2\x55" + ADDRESS + bytes(8))
        if self.case == "wrong-local":
            self.put(b + 4, 0)
        return 0


class Sim(Host, prior.Sim):
    pass


class Original(Host, prior.Original):
    pass


class PathTests(unittest.TestCase):
    def check(self, t, rc):
        log = t.execute()
        self.assertEqual(t.exit, rc, t.msg)
        self.assertIn("No packets sent", t.dialogs[0])
        self.assertCountEqual(t.tables, t.freed)
        self.assertCountEqual(t.opened, t.closed)
        self.assertFalse(t.live_clients or t.actions() or t.sockets or t.start)
        t.clean()
        if t.list_buffer:
            self.assertFalse(any(t.u.mem_read(t.list_buffer, 16384)))
        output = (log + t.msg + "".join(t.debug)).lower()
        for secret in (
            "private",
            "192.0.2.56",
            str(int.from_bytes(ADDRESS, "big")),
            *(str(k) for k in IDS),
        ):
            self.assertNotIn(secret, output)
        self.assertLessEqual(len(t.dialogs[1].splitlines()), 11)
        self.assertLessEqual(max(map(len, t.dialogs[1].splitlines())), 30)
        return t.dialogs[1]

    def success(self, t):
        screen = self.check(t, 0)
        self.assertEqual(
            screen.splitlines(),
            [
                "Host path  Exit 0",
                "WDS OK  P1 OK",
                "IP tables OK",
                "Pairs 4  Idle 3",
                "WWAN OK  N 4",
                "Mapped 4  Live 1",
                "UDP P1 IF OK",
                "P1 bind OK",
                "Spare IF OK",
                "Close OK  Rel 4/4",
            ],
        )
        self.assertEqual(t.selected, [55, 42])
        self.assertEqual(t.bound, [1000])
        self.assertEqual(t.driver_calls, ["open", "list", "close"])
        self.assertEqual([x[3] for x in t.trace], [0x22] * 4 + [0x2D])

    def test_normal(self):
        self.success(Sim())

    def test_loader(self):
        for case, code in (("denied", 10), ("export", 11)):
            t = Sim(case)
            screen = self.check(t, code)
            self.assertIn("QMI loader E5", screen)
            self.assertNotIn("OK", screen)
            self.assertFalse(t.ws or t.driver_calls or t.opened)

    @unittest.skipUnless(
        all(p.exists() for p in (DLL, Q_PATH, DRIVER)), "Prepare 925 inputs"
    )
    def test_stock_client_and_serialized_list(self):
        t = Original()
        t.names = serialize(devices([IDS[2], IDS[3], IDS[0], IDS[1]]))
        self.success(t)

    def test_no_opt_in(self):
        for case in ("back", "cancel", "stranger", "null", "ui-error"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.driver_calls or t.opened or t.ws)

    def test_wwan_failure_still_tests_local_socket(self):
        for case, expected in [
            ("access-wwan", 5),
            ("list-io", 5),
            ("too-large", 13),
            ("bad-luid", 1168),
        ]:
            t = Sim(case)
            screen = self.check(t, 3)
            self.assertIn(f"WWAN E{expected}", screen)
            self.assertIn("P1 bind OK", screen)
            self.assertIn("Spare IF OK", screen)
            self.assertEqual(
                t.driver_calls,
                ["open"] if case == "access-wwan" else ["open", "list", "close"],
            )

    def test_list_shapes(self):
        good = table(devices(IDS))
        for bad in [
            b"",
            word(17),
            word(4) + word(36),
            good[:4] + word(35) + good[8:],
            good[:20] + word(95) + good[24:],
            good[:-1],
            good + bytes(2),
            good.replace(b"D\0e\0", b"Y\0e\0"),
            good.replace(b"-\0", b"+\0"),
            good.replace(b"A\0B\0", b"T\0B\0"),
            good[:-2] + b"X\0",
            table(devices([IDS[1], IDS[2], IDS[1], IDS[0]])),
        ]:
            t = Sim()
            t.names = bad
            self.assertIn("WWAN E13", self.check(t, 3))
        t = Sim()
        t.names = table(devices(IDS[:2]))
        self.assertIn("Mapped 2  Live 1", self.check(t, 3))
        t = Sim()
        t.names = table([n[:16] + n[18:-4] + b"\0\0" for n in devices(IDS)])
        self.success(t)
        t = Sim()
        t.u.mem_write(IT + 8 + 1352 + 12, bytes(16))
        self.assertIn("WWAN E13", self.check(t, 3))

    def test_bad_tables_or_wds_do_not_open_sockets(self):
        for case in (
            "route-error",
            "stack-null",
            "no-ip",
            "access",
            "no-stack",
            "duplicate",
            "short",
        ):
            t = Sim(case)
            self.check(t, 1)
            self.assertFalse(t.ws)
        t = Sim()
        t.runtime_address = ADDRESS[::-1]
        self.assertIn("P1 E1168", self.check(t, 1))
        self.assertFalse(t.ws)
        t = Sim()
        t.scenario[1, 19, 0x2D] = error(15)
        self.assertIn("WDS Q15", self.check(t, 1))
        self.assertFalse(t.ws)
        t = Sim()
        t.scenario[1, 16, 0x22] = prior.UP
        self.check(t, 1)
        self.assertFalse(t.ws)

    def test_address_and_route_identity(self):
        for addr, val in [
            (UT + 8 + 32, 1234),
            (UT + 8 + 40, 63),
            (UT + 8 + 64, 1),
            (UT + 8 + 52, 0),
            (UT, 4097),
            (IT, 300),
            (ST, 4097),
            (RT, 4097),
            (RT + 8 + 208, 551),
            (IT + 8 + 1352 + 8, 55),
        ]:
            t = Sim()
            t.put(addr, val)
            self.check(t, 1)
            self.assertFalse(t.ws)

    def test_ambiguous_spare(self):
        for addr, val in [
            (ST, 2),
            (ST + 4, 63),
            (IT + 8 + 1352 + 1156, 1),
            (RT + 8 + 104 + 76, 300),
        ]:
            t = Sim()
            t.put(addr, val)
            self.assertIn("Spare IF -", self.check(t, 2))
            self.assertEqual(t.selected, [55])

    def test_socket_stages(self):
        for case, text in [
            ("no-ws2", "UDP P1 IF E126"),
            ("missing-bind", "UDP P1 IF E127"),
            ("startup", "UDP P1 IF E10091"),
            ("denied-socket", "UDP P1 IF E10013"),
            ("set-55", "UDP P1 IF E10013"),
            ("get-55", "UDP P1 IF E10013"),
            ("wrong-readback", "UDP P1 IF E13"),
            ("bind-fail", "P1 bind E10013"),
            ("wrong-local", "P1 bind E13"),
            ("set-42", "Spare IF E10013"),
            ("get-42", "Spare IF E10013"),
        ]:
            t = Sim(case)
            self.assertIn(text, self.check(t, 2))
            if case in ("set-55", "get-55", "wrong-readback"):
                self.assertEqual(t.bound, [1000])

    def test_release_errors(self):
        for case in ("close-wwan", "close-socket", "cleanup"):
            t = Sim(case)
            self.assertIn("Close E", self.check(t, 4))
