"""0.22 ARM app. Test both simulated endpoints and genuine QCCI enumeration."""

import unittest
from typing import ClassVar

import test_links as old
from test_catalog import QMUX
from test_directory import Q_PATH, Qmux
from test_status import error
from test_stock import DLL, StockPhone
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1

ST = old.RT + 0x2000


class Channels(old.Links):
    variant = "Transport"

    @staticmethod
    def record(i):
        return old.endpoint(i, i - 15)

    def make_tables(self):
        super().make_tables()
        # Synthetic topology with two up cellular rows and one v4 default.
        # Keep Wi-Fi, a boundary, a self-edge and a stale index out of counts.
        it = old.IT
        self.put(it, 9)
        for i, index in enumerate([31, 42, 55, 57, 61, 62, 63, 64, 65]):
            p = it + 8 + i * 1352
            self.put(p, index * 10)
            self.put(p + 8, index)
            self.put(p + 1128, 71 if i == 0 else 244)
            self.put(p + 1152, 1 if i <= 4 else 2)
            self.put(p + 1156, 1 if index in (31, 55, 63) else 2)
        edges = [
            (62, 42),
            (63, 55),
            (64, 57),
            (65, 61),
            (0, 55),
            (55, 0),
            (31, 55),
            (63, 63),
            (77, 55),
        ]
        self.put(ST, len(edges))
        for i, (hi, lo) in enumerate(edges):
            self.put(ST + 4 + i * 8, hi)
            self.put(ST + 8 + i * 8, lo)

    def dispatch(self, name, a, b, c, d, p):
        if (
            name == "GetProcAddress"
            and a == old.LIB
            and self.string(b, False) == "GetIfStackTable"
        ):
            return 0 if self.case == "no-stack" else self.trap("GetIfStackTable")
        if name == "GetIfStackTable":
            if self.case == "stack-error":
                return 5
            if self.case == "stack-null":
                return 0
            self.put(a, ST)
            self.tables.append(ST)
            return 0
        return super().dispatch(name, a, b, c, d, p)


class Factory(StockPhone, Channels):
    """Leave DllMain, service list, QMUX lookup and open selection intact.

    Execute the RM-892 version handler with a synthetic WDS version cache.
    Stop at device access for client allocation. Simulate send and close.
    """

    variant = "Transport"

    versions: ClassVar = {1: (1, 23)}

    def __init__(self):
        self.qmux_driver = Qmux(self.versions)
        self.queries = []
        self.links = []
        super().__init__("denied")
        base = self.base
        assert self.get(base + 0xA580) == 7
        table = self.get(base + 0xA58C)
        assert (
            self.get(table) == base + 0x687D and self.get(table + 12) == base + 0x6A4D
        )
        for i in range(6):
            slot = base + 0xA58C + i * 8
            assert self.get(slot) == table and self.get(self.get(slot + 4)) == 16 + i
        self.put(table + 4, self.trap("transport.send"))
        self.put(table + 8, self.trap("transport.close"))
        for rva in (0x5710, 0x58B4):
            self.u.hook_add(
                UC_HOOK_CODE, self.allocate, begin=base + rva, end=base + rva
            )

    def allocate(self, u, pc, size, data):
        if pc == self.base + 0x5710:
            result = 123
        else:
            assert pc == self.base + 0x58B4 and self.active is None
            self.sid = u.reg_read(UC_ARM_REG_R0)
            assert self.sid in self.versions
            link = u.reg_read(UC_ARM_REG_R1)
            assert 0 <= link < 4
            self.links.append(link)
            self.active = 16 + link
            self.opens.append(self.active)
            result = 1
        u.reg_write(UC_ARM_REG_R0, result)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def dispatch(self, name, a, b, c, d, p):
        if name == "GetProcAddress" and a == old.LIB:
            return Channels.dispatch(self, name, a, b, c, d, p)
        if name == "stock.CreateFileA":
            assert self.string(a, False) == r"\\.\QMUX\QmuxDevice"
            return 123
        if name == "stock.DeviceIoControl":
            assert (
                a == 123
                and b == QMUX
                and d == 8
                and p[1] == 4
                and self.get(c) in self.versions
            )
            self.queries.append(self.get(c + 4))
            data, _ = self.qmux_driver.query(b, bytes(self.u.mem_read(c, d)), p[1])
            self.u.mem_write(p[0], data)
            self.put(p[2], len(data))
            return 1
        return super().dispatch(name, a, b, c, d, p)

    def transport(self, name, a, b, c, d, p):
        assert self.active is not None and self.get(a + 16) == self.active
        if name == "send":
            self.client = self.get(a)
            # Adapt the simulated send to the existing receive fixture.
            b = 0x7001F8E0
            assert self.get(a + 12) == self.sid
            self.put(b, self.sid)
            return super().transport(name, 1000 + self.sid, b, c, d, p)
        assert name == "close"
        self.released.append(self.active)
        self.active = None
        return 0

    def expected(self, sid, msg):
        assert sid == 1
        return old.FRAME[msg]

    def respond(self, sid, msg, request):
        return self.answer(self.active, msg, request)


class Previous(Factory):
    variant = "Links"


class TransportTests(unittest.TestCase):
    check = old.LinkTests.check

    def four(self, t):
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "Cell up/all 2/8",
                "HW 4  Filter 4",
                "Stack up/all 1/4",
                "Default v4/v6 1/0",
                "QMUX 4  WDS 6",
                "1.16 L1  Q15",
                "2.17 L2  OK P1 F4 I0",
                "3.18 L1  Q15",
                "4.19 L1  Q15",
                "L2 up  P slot  F IP  I IM",
                "Rel OK  Exit 0",
            ],
        )
        self.assertEqual(t.wire, [(i, m) for i in range(16, 20) for m in (0x22, 0x2D)])
        self.assertEqual(t.released, [16, 17, 18, 19])

    def test_unsorted(self):
        self.four(Channels())

    @unittest.skipUnless(
        DLL.is_file() and Q_PATH.is_file(), "Prepare 925 QCCI and QMUX"
    )
    def test_factory(self):
        # Same emulated hardware in both runs. Older app misses the only
        # connected test channel because it requires transport 1 throughout.
        t = Previous()
        self.assertEqual(
            self.check(t, 1).splitlines(),
            [
                "Cell up/all 2/8",
                "Default v4/v6 1/0",
                "QMUX 1  WDS 6",
                "16 L1  Q15",
                "17 absent",
                "18 absent",
                "19 absent",
                "L2 up  P slot  F IP  I IM",
                "Rel OK  Exit 1",
            ],
        )
        self.assertEqual(t.queries, list(range(6)) * 3)
        self.assertEqual(t.links, [0])
        t = Factory()
        self.four(t)
        self.assertEqual(t.queries, list(range(6)) * 9)
        self.assertEqual(t.links, [0, 1, 2, 3])
        self.assertEqual(t.waits, [1500] * 8)

    def test_rm892_screen(self):
        t = Channels()
        for i in range(1, 5):
            t.put(old.IT + 8 + 1352 * i + 1152, 0)
        t.replies[17], t.replies[19] = t.replies[19], t.replies[17]
        self.assertEqual(
            self.check(t).splitlines(),
            [
                "Cell up/all 2/8",
                "HW 0  Filter 4",
                "Stack up/all 1/4",
                "Default v4/v6 1/0",
                "QMUX 4  WDS 6",
                "1.16 L1  Q15",
                "2.17 L1  Q15",
                "3.18 L1  Q15",
                "4.19 L2  OK P1 F4 I0",
                "L2 up  P slot  F IP  I IM",
                "Rel OK  Exit 0",
            ],
        )

    def test_all_down(self):
        t = Channels()
        t.replies[17] = [old.DOWN, error(15)]
        self.assertEqual(self.check(t).count("L1  Q15"), 4)

    def test_filter(self):
        t = Channels()
        t.ids = [
            old.endpoint(16, 0),
            t.record(16),
            old.endpoint(17),
            t.record(18),
            t.record(18),
            bytes([4, 2, 19, 0]) + bytes(16),
            t.record(20),
        ]
        s = self.check(t, 1)
        for text in ("QMUX 1  WDS 7", "1.17 skip v1", "18 duplicate", "4.19 skip v2"):
            self.assertIn(text, s)
        self.assertEqual(t.opens, [16])
        for case, rc in (
            ("list-error", 12),
            ("truncated", 12),
            ("export", 11),
            ("denied", 10),
        ):
            t = Channels(case)
            self.check(t, rc)
            self.assertFalse(t.opens)

    def test_stack(self):
        for case, code in (
            ("no-stack", 127),
            ("stack-error", 5),
            ("stack-null", 13),
            ("oversized-stack", 13),
        ):
            t = Channels(case)
            if case == "oversized-stack":
                t.put(ST, 4097)
            self.assertIn(f"Stack up/all E{code}", self.check(t, 1))
            self.assertEqual(len(t.wire), 8)
        t = Channels()
        t.put(ST, 0)
        self.assertIn("Stack up/all 0/0", self.check(t))
        t = Channels()
        t.put(old.IT + 8 + 1352 * 6 + 1156, 2)
        self.assertIn("Stack up/all 0/4", self.check(t))

    def test_stop(self):
        for case in ("back", "cancel", "null", "stranger", "ui-error"):
            t = Channels(case)
            self.assertEqual(t.execute(), "")
            self.assertFalse(t.loaded or t.tables or t.seen or t.opens)
        for case in ("timeout", "oversize", "release-error"):
            t = Channels(case)
            self.check(t, 1)
            self.assertEqual(t.released, [16])
