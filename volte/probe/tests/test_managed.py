"""Exercise the 0.34 foreground app in ARM. No real radio, CM, network or storage."""

import struct
import unittest

import test_paired as pair
from test_arm import tlv, word
from test_cellular import CFG, TYPES
from test_cm_save import provision
from test_config import NET, WWAN
from test_host_path import LOCAL, SOCKETS, UT, WS2
from test_inventory import directory, entry
from test_links import IT, LIB, RT, UP
from test_routes import CELL, NORMAL, WIFI, record
from test_session import ACTIVE
from test_status import OK

KEY = "LQ34-123abcde"
P1 = bytes([192, 0, 2, 56])
P6 = bytes([198, 51, 100, 43])
CM = r"C:\Windows\System32\CmNet.dll"
EXPORTS = [
    "CmApiInit",
    "CmApiDeinit",
    "CmEnumConnectionsConfigByType",
    "CmGetConnectionConfig",
    "CmAddConnectionConfig",
    "CmDeleteConnectionConfig",
    "CmSetAcquireTimeout",
    "CmGetNextCandidateConnection",
    "CmGetConnectionDetailsByHandleWithDetailsLevel",
    "CmAcquireConnection",
    "CmReleaseConnection",
    "CmCreateSession",
    "CmCloseSession",
    "CmSetRequirements",
    "CmGetFirstCandidateConnection",
]


class Managed:
    variant = "Managed"
    budget = 70_000_000
    create = tuple(x.replace(b"31-", b"34-") for x in pair.CREATE)
    fields = tuple(x.replace(b"31-", b"34-") for x in pair.FIELDS)

    def __init__(self, *args):
        super().__init__(*args)
        self.cm = []
        self.session = None
        self.record34 = None
        self.saved = None
        self.keys = {}
        self.active = False
        self.acquired = False
        self.init = False
        self.nt = 0
        self.nd = 0
        self.passes = 0
        self.ip_reads = 0
        self.sleeps = []
        self.ws = []
        self.requested = []
        self.second = 17
        self.put(RT, 3)
        self.put(RT + 8 + 104 + 76, 0)

    def payload(self, h, sid, i, msg):
        if sid == 1 and msg == 0x2D:
            return tlv(16, word(0x19D01 if i == 19 else 0x19D09))
        assert sid != 1 or msg in [0x22, 0x27, 0x29, 0x2A, 0x2B, 0x6B]
        if msg == 0x29:
            assert not self.active and not self.init
        return super().payload(h, sid, i, msg)

    def answer(self, h, sid, i, msg):
        if sid == 1 and msg == 0x2D and i == 19:
            self.trace.append((h, sid, i, msg))
            return ACTIVE + tlv(0x1E, P1[::-1])
        if sid == 1 and self.active and i == self.second and msg in (0x22, 0x2D):
            self.trace.append((h, sid, i, msg))
            if msg == 0x22:
                return UP
            self.ip_reads += 1
            apn = b"private" if self.case == "foreign-apn" else b"ims"
            slot = 2 if self.case == "foreign-slot" else self.ids[0]
            addr = P1 if self.case == "same-ip" else P6
            return (
                OK
                + tlv(0x14, apn)
                + tlv(0x1F, bytes([0, slot]))
                + tlv(0x1E, addr[::-1])
                + tlv(0x2B, b"\4")
                + tlv(0x2C, b"\0")
                + tlv(0x22, b"\1")
                + tlv(0x23, b"\0" if self.case == "empty" else b"\1\x09\x02\x00\xc0")
                + tlv(0x24, b"\0")
            )
        return super().answer(h, sid, i, msg)

    def addresses(self, b):
        rows = [(55, P1)]
        if (
            self.active
            and self.case != "no-windows"
            and not (self.case == "later" and self.ip_reads < 3)
        ):
            rows.append((42, P6))
        self.put(UT, len(rows))
        for j, (idx, ip) in enumerate(rows):
            r = UT + 8 + j * 80
            self.u.mem_write(r, bytes(80))
            self.put(r, 2)
            self.u.mem_write(r + 4, ip)
            self.put(r + 32, idx * 10)
            self.put(r + 40, idx)
            self.put(r + 52, 300)
            self.put(r + 64, 4)
        self.put(b, UT)
        self.tables.append(UT)
        return 0

    def dispatch(self, name, a, b, c, d, p):
        if name == "Sleep" and a == 1000:
            self.sleeps.append(a)
            return 0
        if (
            name == "GetProcAddress"
            and a == LIB
            and self.string(b, False) == "GetUnicastIpAddressTable"
        ):
            return self.trap("GetUnicastIpAddressTable")
        if name == "GetUnicastIpAddressTable":
            assert a == 2
            return self.addresses(b)
        if name == "GetIfTable2":
            self.put(IT + 8 + 1352 + 1156, 1 if self.active else 2)
            if self.case == "new-default":
                self.put(RT + 8 + 104 + 76, 300 if self.active else 0)
        if name == "LoadLibraryExW" and self.string(a) in (CM, WS2):
            return 73 if self.string(a) == CM else SOCKETS
        if name == "GetProcAddress" and a in (73, SOCKETS):
            sym = self.string(b, False)
            assert sym in (EXPORTS if a == 73 else LOCAL)
            return (
                0
                if self.case == "no-api" and sym == "CmAcquireConnection"
                else self.trap(sym)
            )
        if name in LOCAL:
            assert self.active and self.acquired and self.session
            self.ws.append(name)
            if name == "socket":
                assert (a, b, c) == (2, 2, 17)
                return 490
            if name == "bind":
                assert a == 490 and c == 16
                assert self.u.mem_read(b, c) == word(2) + P6 + bytes(8)
                return -1 if self.case == "bind" else 0
            if name == "getsockname":
                assert a == 490 and self.get(c) == 16
                self.u.mem_write(
                    b,
                    b"\2\0\xdd\x13"
                    + (P1 if self.case == "wrong-addr" else P6)
                    + bytes(8),
                )
                return 0
            if name == "WSAGetLastError":
                return 10013
            assert name in ("WSAStartup", "closesocket", "WSACleanup")
            return 0
        if name in EXPORTS:
            self.cm.append(name)
            return self.manager(name, a, b, c, d, p)
        return super().dispatch(name, a, b, c, d, p)

    def manager(self, name, a, b, c, d, p):
        if name == "CmApiInit":
            self.init = True
            return 1
        assert self.init
        if name == "CmApiDeinit":
            assert not self.session
            self.init = False
            return 0
        if name == "CmEnumConnectionsConfigByType":
            assert struct.pack("<4I", a, b, c, d) == TYPES[self.nt]
            names = [NORMAL] if not self.nt else []
            self.nt += 1
            self.u.mem_write(p[0], directory(names))
            self.put(p[1], 140)
            return 5 if self.case == "list-denied" else 0
        if name == "CmGetConnectionConfig":
            key = self.string(a)
            assert self.get(b) == 4 and self.get(c) == 0x418
            if key == NORMAL:
                blob = entry(TYPES[0], "IMS" if self.case == "existing" else "private")
            else:
                assert key == KEY
                blob = self.record34
                if self.case == "collision":
                    blob = entry(TYPES[0], "foreign")
                if not blob:
                    return 13022
            self.u.mem_write(b, bytes(blob))
            return 0
        if name == "CmAddConnectionConfig":
            assert self.string(a) == KEY and c == 0x418 and self.nt == 4
            assert self.pair and not self.record34 and not self.saved
            self.saved = bytes(self.u.mem_read(b, c))
            if self.case == "add-denied":
                return 13029
            self.record34 = self.saved
            if self.case == "changed":
                self.record34 = entry(TYPES[0], "other")
            if self.case == "lost-add":
                return 13032
            return 0
        if name == "CmDeleteConnectionConfig":
            assert (
                self.string(a) == KEY
                and self.record34 == self.saved
                and not self.acquired
                and not self.session
            )
            if self.case == "delete":
                return 5
            if self.case != "kept":
                self.record34 = None
            return 0
        if name == "CmCreateSession":
            assert self.record34 == self.saved and not self.session
            self.passes += 1
            self.session = 82 + self.passes
            return self.session
        if name == "CmCloseSession":
            assert a == self.session
            self.session = None
            return 1 if self.case == "close" else 0
        assert self.session
        if name == "CmSetAcquireTimeout":
            assert (a, b) == (self.session, 15000)
            return 13030 if self.case == "timeout" else 0
        if name == "CmSetRequirements":
            assert a == self.session
            expected = [4, 1, 3, 2, 1] if self.passes == 1 else [4, 0]
            assert self.u.mem_read(b, c) == b"".join(map(word, expected))
            return 0
        if name == "CmGetFirstCandidateConnection":
            assert a == self.session and self.string(b) == KEY and not c
            self.put(d, 90)
            return 0
        if name == "CmGetNextCandidateConnection":
            assert a == self.session
            if (
                self.nd >= 2 * self.passes
                or self.case == "only-p1"
                or (self.case == "second" and self.passes == 1)
            ):
                return 13012
            self.put(b, 91)
            return 0
        if name == "CmGetConnectionDetailsByHandleWithDetailsLevel":
            assert a in (90, 91) and self.get(c) == 1000
            self.nd += 1
            key = KEY if a == 91 else NORMAL
            if self.nd == 3 and self.case == "swapped":
                key = NORMAL
            self.u.mem_write(b, record(key, WIFI if self.case == "wifi" else CELL))
            return 0
        if name == "CmAcquireConnection":
            assert (
                a == 91
                and self.nd >= 3
                and not self.requested
                and self.record34 == self.saved
            )
            self.requested.append(a)
            if self.case == "acquire":
                return 13015
            self.acquired = True
            self.active = self.case != "no-session"
            return 0
        assert name == "CmReleaseConnection" and a == 91 and self.acquired
        self.acquired = False
        if self.case == "changed-after":
            self.record34 = bytearray(self.record34)
            self.record34[0x125] = 45
        if self.case != "stays-up":
            self.active = False
        return 13020 if self.case == "release" else 0


class Sim(Managed, pair.Sim):
    pass


class Original(Managed, pair.Original):
    pass


class ManagedTests(unittest.TestCase):
    def check(self, t, code=0):
        log = t.execute()
        self.assertEqual(t.exit, code, t.msg)
        self.assertEqual(len(t.dialogs), 2)
        self.assertIn("Charges", t.dialogs[0])
        self.assertIn("until done", t.dialogs[0])
        out = t.dialogs[1]
        self.assertLessEqual(len(out.splitlines()), 11)
        self.assertLessEqual(max(map(len, out.splitlines())), 30)
        self.assertEqual("CHECK CLEANUP" in out, code == 4)
        self.assertFalse(t.live_clients or t.init or t.session or t.acquired)
        self.assertCountEqual(t.tables, t.freed)
        self.assertCountEqual(t.opened, t.closed)
        self.assertLessEqual(len(t.requested), 1)
        self.assertLessEqual(t.cm.count("CmAddConnectionConfig"), 1)
        self.assertLessEqual(t.cm.count("CmDeleteConnectionConfig"), 1)
        self.assertFalse(set(t.actions()) - {0x27, 0x29})
        t.clean()
        for key in (
            "private",
            KEY.lower(),
            "la34-",
            "lb34-",
            "198.51.100.43",
            "192.0.2.56",
            *(
                str(int.from_bytes(ip, order))
                for ip in (P1, P6)
                for order in ("little", "big")
            ),
        ):
            self.assertNotIn(key, (log + t.msg + "".join(t.debug)).lower())
        if code != 4:
            self.assertFalse(t.record34 or t.active)
            self.assertEqual(t.profiles, pair.factory())
        return out

    def test_034_on_rm892(self):
        t = Sim("add-denied")
        self.assertEqual(
            self.check(t, 2).splitlines(),
            [
                "Win IMS v4  Exit 2",
                "Gate select",
                "CM OK  Pair OK/OK",
                "Add E13029  Own -",
                "Find - N0  Up -",
                "Rel -/-  Del -/OK",
                "Drop OK/OK Lists OK",
                "P1 OK Rt OK Q36/36",
            ],
        )
        self.assertFalse(t.requested or t.ws)
        self.assertNotIn("CmDeleteConnectionConfig", t.cm)

    def test_success(self):
        t = Sim()
        s = self.check(t)
        self.assertEqual(
            s.splitlines(),
            [
                "Win IMS v4  Exit 0",
                "Gate OK",
                "CM OK  Pair OK/OK",
                "Add OK  Own OK",
                "Find OK N2  Up OK",
                "Link 17 P6  ims 1 R1",
                "Win 2  Bind OK",
                "PCO 1 IM 0  4/N 1/0",
                "Rel OK/OK  Del OK/OK",
                "Drop OK/OK Lists OK",
                "P1 OK Rt OK Q50/50",
            ],
        )
        self.assertEqual(t.requested, [91])
        self.assertEqual(
            t.ws,
            [
                "WSAStartup",
                "socket",
                "bind",
                "getsockname",
                "closesocket",
                "WSACleanup",
            ],
        )
        self.assertEqual(tuple(t.actions()), pair.PAIRS)
        self.assertLess(
            t.cm.index("CmReleaseConnection"), t.cm.index("CmDeleteConnectionConfig")
        )

    @unittest.skipUnless(
        all(p.exists() for p in (NET, CFG, WWAN, pair.DLL, pair.Q_PATH, pair.MBB)),
        "Prepare 925 inputs",
    )
    def test_factory_record_and_modem_selection(self):
        import pefile
        from test_activation import Activation
        from test_channels import pinned
        from test_publication import from_provider
        from test_secondary import EMPTY, LTE, system

        t = Original()
        self.check(t)
        self.assertEqual(("add", t.saved), provision())
        names = {
            e.name for e in pefile.PE(data=pinned(NET)).DIRECTORY_ENTRY_EXPORT.symbols
        }
        self.assertTrue(all(n.encode() in names for n in EXPORTS))
        body = from_provider(0, t.saved[0x158:])
        self.assertEqual(body, from_provider(0))
        self.assertTrue(t.pair)
        m = Activation(t.pair[1].copy())
        m.gpp = t.pair[0].copy()
        msg, request = m.activate(record=t.saved[0x158:], wire=system(LTE, EMPTY))
        self.assertEqual(msg, 0x20)
        self.assertEqual(request[0x31] + request[0x32], bytes(t.ids))
        m.finish(True)
        self.assertEqual(m.links, [1])
        self.assertEqual(t.requested, [91])

    def test_no_opt_in(self):
        for case in ("back", "cancel", "null", "ui-error", "stranger"):
            t = Sim(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.cm or t.ws or t.opened)

    def test_preflight(self):
        for case, code in (
            ("no-api", 1),
            ("list-denied", 1),
            ("collision", 1),
            ("existing", 1),
            ("denied", 10),
            ("export", 11),
            ("no-file", 15),
        ):
            t = Sim(case)
            self.check(t, code)
            self.assertFalse(t.actions() or t.saved or t.ws)
        t = Sim()
        t.scenario[9, 16, 0x2F] = pair.error(3)
        self.check(t, 1)
        self.assertFalse(t.cm or t.actions())

    def test_no_wrong_target(self):
        for case in ("add-denied", "timeout", "only-p1", "wifi", "swapped"):
            t = Sim(case)
            self.check(t, 2)
            self.assertFalse(t.requested or t.ws)
            self.assertEqual(tuple(t.actions()), pair.PAIRS)
            self.assertEqual("CmDeleteConnectionConfig" in t.cm, case != "add-denied")
        t = Sim("acquire")
        self.assertIn("Up E13015", self.check(t, 2))
        self.assertNotIn("CmReleaseConnection", t.cm)
        self.assertFalse(t.ws)

    def test_delays_or_no_proxy(self):
        for case in ("empty", "later", "second"):
            t = Sim(case)
            t.second = 18
            s = self.check(t)
            self.assertIn("Link 18 P6", s)
            if case == "empty":
                self.assertIn("4/N 0/0", s)
            if case == "later":
                self.assertEqual(t.sleeps, [1000] * 2)
            if case == "second":
                self.assertEqual(t.passes, 2)

    def test_missing_evidence(self):
        for case in (
            "foreign-apn",
            "foreign-slot",
            "same-ip",
            "no-session",
            "no-windows",
            "new-default",
            "bind",
            "wrong-addr",
        ):
            t = Sim(case)
            self.check(t, 3)
            self.assertEqual(t.requested, [91])
            self.assertEqual(t.cm.count("CmReleaseConnection"), 1)
            self.assertEqual("bind" in t.ws, case in ("bind", "wrong-addr"))
            self.assertEqual(tuple(t.actions()), pair.PAIRS)

    def test_ownership_and_teardown(self):
        for case in (
            "release",
            "close",
            "delete",
            "kept",
            "changed",
            "changed-after",
            "lost-add",
            "stays-up",
        ):
            t = Sim(case)
            self.check(t, 4)
            self.assertEqual(tuple(t.actions()), (39, 39))
            self.assertEqual(
                "CmDeleteConnectionConfig" in t.cm,
                case in ("delete", "kept", "stays-up"),
            )
            if case == "stays-up":
                self.assertEqual(len(t.sleeps), 11)
        for case in (
            "lost-create-0",
            "lost-create-1",
            "lost-delete-0",
            "lost-delete-1",
        ):
            t = Sim(case)
            self.check(t, 4)
            if "create" in case:
                self.assertFalse(t.saved)
