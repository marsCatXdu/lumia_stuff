"""Run the RM-892 WWAN provider and miniport on invented adapter and WDS data.

No I/O, radio, drivers or networking on the host. All offsets are RVAs of the
pinned images. The VMs do not share pointers, services or kernel state.
"""

import unittest

from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_config import WWAN, wide
from test_connection import ADAPTER, BODY, INFO, INPUT, TXN, Model, encode, fields, get
from test_idl import DLL, MBB
from test_publication import (
    ADDRESS,
    COMPLETION,
    OK,
    SESSION_HANDLE,
    Publication,
    from_provider,
)
from test_status import error
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R10,
    UC_ARM_REG_SP,
)

POOL, CONN = STOP + 0x1000, STOP + 0x2000
LTE = OK + tlv(16, b"\0\1\0" + word(0x20) + word(0))


def row(i):
    return POOL + 0xA0 + 72 * i


class Picker:
    """Execute GetNextAvailableDevice, reservation and release. Model refresh."""

    def __init__(self, rows, key=0):
        self.u, self.base, self.traps = guest(WWAN)
        self.locks = []
        self.refreshes = 0
        self.make_available = None
        u = self.u
        u.mem_write(POOL + 0x98, word(len(rows)))
        for i, (busy, ready, group, state) in enumerate(rows):
            u.mem_write(row(i), word(busy))
            u.mem_write(row(i) + 0x30, word(ready) + word(group) + word(state))
        u.mem_write(CONN + 0x28, word(POOL))
        u.mem_write(CONN + 0xC20, word(key))
        # A nonempty name skips the unrelated ANSI conversion helper.
        u.mem_write(CONN + 0x44, word(STOP + 0x5000) + word(STOP + 0x5001))
        u.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, u, pc, size, ctx):
        a, b = [u.reg_read(r) for r in REGS[:2]]
        if pc in self.traps:
            name = self.traps[pc]
            if name == "EnterCriticalSection":
                assert a in (POOL + 0x34, CONN + 0xBCC)
                self.locks.append(a)
            else:
                assert name == "LeaveCriticalSection" and self.locks.pop() == a
            return
        if pc == self.base + 0x2A50C:
            assert (a, b) == (POOL, 1)
            self.refreshes += 1
            if self.make_available is not None:
                u.mem_write(row(self.make_available) + 0x30, word(1))
        elif pc != self.base + 0x2A000:  # trace
            return
        u.reg_write(UC_ARM_REG_R0, 0)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def pick(self, allocate=1):
        result = call(self.u, self.base + 0x1E130, [CONN, allocate])
        assert not self.locks and get(self.u, CONN + 0x2C) == result
        return result

    def release(self):
        device = self.pick(0)
        assert device
        call(self.u, self.base + 0x2A4D0, [POOL, device])
        assert not self.locks and not get(self.u, device)
        # The caller owns the connection's cached reference.
        self.u.mem_write(CONN + 0x2C, word(0))


@unittest.skipUnless(WWAN.is_file(), "Prepare RM-892 provider")
class PickerTests(unittest.TestCase):
    free = (0, 1, 0, 1)
    busy = (1, 1, 0, 1)

    def test_predicates_and_release(self):
        for skipped in [self.busy, (0, 0, 0, 1), (0, 1, 1, 1), (0, 1, 0, 2)]:
            p = Picker([skipped, self.free, self.free, self.busy])
            before = bytes(p.u.mem_read(row(0), 72 * 4))
            self.assertEqual(p.pick(0), 0)
            self.assertEqual(p.pick(), row(1))
            self.assertEqual(get(p.u, row(1)), 1)
            self.assertEqual(p.pick(), row(1))
            self.assertEqual(p.refreshes, 0)
            p.release()
            self.assertEqual(p.u.mem_read(row(0), 72 * 4), before)

    def test_no_spare(self):
        p = Picker([self.busy] * 4)
        self.assertEqual(p.pick(), 0)
        self.assertEqual(p.refreshes, 1)
        self.assertEqual([get(p.u, row(i)) for i in range(4)], [1] * 4)

    def test_refresh_then_retry(self):
        p = Picker([self.free, (0, 0, 1, 1)], key=1)
        p.make_available = 1
        self.assertEqual(p.pick(), row(1))
        self.assertEqual(p.refreshes, 1)

    def test_existing_reference_does_not_rescan(self):
        p = Picker([self.free, self.busy])
        p.u.mem_write(CONN + 0x2C, word(row(1)))
        self.assertEqual(p.pick(), row(1))
        self.assertEqual(get(p.u, row(0)), 0)


def settings(kind, name, ip, enabled=True):
    apn, family, on = (0xA1, 0xA2, 0xA9) if kind else (0x14, 0x11, 0x2F)
    wire = OK + tlv(apn, name) + tlv(family, bytes([ip]))
    if enabled is not None:
        wire += tlv(on, bytes([enabled if kind else not enabled]))
    return wire


def listing(kind, slots):
    items = b"".join(bytes([kind, i, 0]) for i in slots)
    return OK + tlv(1, bytes([len(slots)]) + items)


class Activation(Publication):
    def __init__(self, other, fallback=13):
        super().__init__()
        self.gpp = {1: settings(0, b"net", 0), 6: settings(0, b"ims", 0)}
        for i in range(2, 6):
            self.gpp[i] = settings(0, b"APN", 3)
        self.other = other
        self.reads = []
        self.fallback = fallback
        self.u.mem_write(ADAPTER + 0x1804, b"net\0")

    def hook(self, u, pc, size, data):
        off = pc - self.base
        if off in (0x24F44, 0x25040):
            # Override Model's list/settings stubs. Run the original code.
            return
        if off == 0x27DAA:
            u.emu_stop()  # end of data-system update, before NDIS callbacks
            return
        a, b, c, d = [u.reg_read(r) for r in REGS]
        if off == 0x765C and c in (0x20, 0x28, 0x2A, 0x2B):
            # Model one allocated transaction. Let the driver build the body.
            assert (a, b, d) == (ADAPTER, 0, INFO if c == 0x20 else 0)
            u.mem_write(TXN, bytes(256))
            u.mem_write(TXN + 0x28, word(c) + word(BODY))
            if c == 0x20:
                u.mem_write(TXN + 0x30, word(484) + word(self.base + 0x1EDAD))
            u.mem_write(BODY, bytes(4096))
            ret = TXN
        elif off == 0x7448 and get(u, TXN + 0x28) in (0x20, 0x28, 0x2A, 0x2B):
            assert (a, b) == (ADAPTER, TXN)
            u.emu_stop()
            return
        elif self.traps.get(pc) == "strnlen":
            assert (a, b) == (ADAPTER + 0x1804, 0x97)
            assert u.mem_read(a, 4) == b"net\0"
            ret = 3
        else:
            return super().hook(u, pc, size, data)
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def network(self, wire=LTE):
        u = self.u
        self.decode_reply(0x6B, wire)
        for reg, val in zip(REGS, [ADAPTER, TXN, 0, 0]):
            u.reg_write(reg, val)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.emu_start(self.base + 0x167C9, STOP, count=50000)
        assert u.reg_read(UC_ARM_REG_PC) == self.base + 0x27DAA
        return get(u, ADAPTER + 0x8FF4), get(u, ADAPTER + 0x8F20)

    def activate(
        self,
        collision=False,
        wire=LTE,
        expected=(1, 0x20),
        record=None,
        keep_cached=False,
    ):
        assert self.network(wire) == expected
        u = self.u
        # Idle, ready, attached. All IDs, cached slots and list nodes are
        # invented. A second synthetic adapter owns a different connection.
        u.mem_write(ADAPTER + 0x8C04, b"\1")
        u.mem_write(ADAPTER + 0x374, word(1))
        u.mem_write(ADAPTER + 0x9000, word(2))
        u.mem_write(ADAPTER + 0xC4, b"\1\0\1\0")
        u.mem_write(ADAPTER + 0x883C, bytes([1, 1, 255, 255, 255]))
        if not keep_cached:
            u.mem_write(ADAPTER + 0x8841, bytes([4, self.fallback]))
        head = self.base + 0x454E0
        peer = ADAPTER + 0x10000
        u.mem_map(peer, 0x10000)
        u.mem_write(head, word(peer) * 2)
        u.mem_write(peer, word(head) * 2)
        u.mem_write(peer + 0xAC, word(42 if collision else 41))
        u.mem_write(INPUT, from_provider(0, record))
        u.mem_write(INPUT + 4, word(42) + word(1))
        for reg, val in [
            (UC_ARM_REG_SP, SP),
            (UC_ARM_REG_R6, ADAPTER),
            (UC_ARM_REG_R5, INFO),
            (UC_ARM_REG_R4, self.base + 0x42170),
            (UC_ARM_REG_R10, STOP + 0x9020),
        ]:
            u.reg_write(reg, val)
        pc = self.base + 0x240FD
        for _ in range(40):
            u.emu_start(pc, self.base + 0x24862, count=50000)
            assert get(u, peer + 0xAC) == (42 if collision else 41)
            if u.reg_read(UC_ARM_REG_PC) == self.base + 0x24862:
                return None, get(u, INFO + 0xAC)
            assert u.reg_read(UC_ARM_REG_PC) == self.base + 0x7448
            msg = get(u, TXN + 0x28)
            if msg in (0x20, 0x28):
                # Stop before the first Start or Modify. Encode for inspection.
                return msg, fields(encode(msg, bytes(u.mem_read(BODY, 4096))))
            assert msg in (0x2A, 0x2B)
            kind = get(u, BODY + 4 if msg == 0x2A else BODY)
            assert kind in (0, 1)
            profiles = self.other if kind else self.gpp
            if msg == 0x2A:
                assert u.mem_read(BODY, 1) == b"\1"
                wire = listing(kind, sorted(profiles))
                self.reads.append((kind, None))
            else:
                index = u.mem_read(BODY + 4, 1)[0]
                wire = profiles[index]
                self.reads.append((kind, index))
            # Feed a synthetic wire reply through the miniport decoder and
            # dispatcher, then resume the synchronous caller after its queue.
            ctx = u.context_save()
            stack = bytes(u.mem_read(SP - 0x1000, 0x1300))
            self.response(msg, wire)
            u.mem_write(SP - 0x1000, stack)
            u.context_restore(ctx)
            u.reg_write(UC_ARM_REG_R0, 0)
            pc = u.reg_read(UC_ARM_REG_LR)
        raise AssertionError("Unexpected number of reads")

    def finish(self, dequeue):
        u = self.u
        head = INFO + 0xC8
        assert u.mem_read(head, 8) == word(TXN) * 2
        assert u.mem_read(TXN, 8) == word(head) * 2
        if dequeue:
            # Model retirement of the final pending request before dispatch.
            u.mem_write(head, word(head) * 2)
        self.response(0x20, OK + SESSION_HANDLE, INFO)
        self.indicate()
        self.worker()


@unittest.skipUnless(
    all(p.is_file() for p in (MBB, WWAN, DLL)), "Prepare RM-892 inputs"
)
class ActivationTests(unittest.TestCase):
    match = settings(1, b"ims", 0)

    def test_factory_second_placeholder(self):
        m = Model("")
        m.message = 0x27
        u = m.u
        u.reg_write(UC_ARM_REG_R5, ADAPTER)
        u.reg_write(UC_ARM_REG_R6, m.base + 0x42170)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.emu_start(m.base + 0xF795, m.base + 0xF7A6, count=30000)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), m.base + 0x7448)
        raw = encode(0x27, bytes(u.mem_read(BODY, 4096)))
        self.assertEqual(
            fields(raw), {1: b"\1", 0x8F: b"\0", 0xA1: b"APN", 0xA2: b"\2", 0xA8: b"\3"}
        )

    def test_lte_can_prepare_another_write(self):
        for reply, cached in [
            (None, 13),
            (settings(1, b"APN", 2), 14),
            (settings(1, b"ims", 2), 11),
            (settings(1, b"IMS", 0), 12),
            (settings(1, b"ims", 0, False), 18),
            (error(3), 19),
        ]:
            with self.subTest(cached=cached):
                m = Activation({8: reply} if reply else {}, cached)
                self.assertEqual(
                    m.activate(),
                    (
                        0x28,
                        {1: bytes([1, cached]), 0xA1: b"ims", 0xA2: b"\0", 0xA9: b"\1"},
                    ),
                )
                self.assertEqual(m.u.mem_read(ADAPTER + 0x883F, 2), b"\6\xff")
                self.assertIn((1, None), m.reads)

    def test_two_matches_through_link(self):
        for enabled, dequeue in [(True, True), (None, False)]:
            m = Activation(
                {8: settings(1, b"APN", 2), 10: settings(1, b"ims", 0, enabled)}
            )
            self.assertEqual(
                m.activate(),
                (
                    0x20,
                    {
                        0x16: b"\0",
                        0x19: b"\4",
                        0x30: b"\1",
                        0x31: b"\6",
                        0x32: b"\x0a",
                        0x35: b"\1",
                    },
                ),
            )
            self.assertEqual(
                m.reads,
                [(0, i) for i in [None, 1, 2, 3, 4, 5, 6]]
                + [(1, None), (1, 8), (1, 10)],
            )
            self.assertEqual(m.u.mem_read(ADAPTER + 0x9074, 8), wide("ims"))
            m.finish(dequeue)
            self.assertEqual(m.links, [1] if dequeue else [])
            if dequeue:
                self.assertEqual(m.u.mem_read(ADAPTER + 0x8E9C, 4), ADDRESS[::-1])
            else:
                self.assertEqual(m.waits, [(COMPLETION, 0x102)])

    def test_order_of_profile_selection_and_collision_check(self):
        # A collision check is too late to prevent a profile modification.
        self.assertEqual(Activation({8: self.match}).activate(True), (None, 0xC0040003))
        self.assertEqual(Activation({}).activate(True)[0], 0x28)

    def test_missing_primary_match(self):
        for data in (settings(0, b"ims", 3), error(3), None):
            m = Activation({8: self.match})
            if data:
                m.gpp[6] = data
            else:
                del m.gpp[6]
            msg, proposed = m.activate()
            self.assertEqual(msg, 0x28)
            self.assertEqual(proposed[1], b"\0\4")

    def test_non_singleton_radio_reports(self):
        # All of these produce "LTE row 0" on 0.29. Include control cases
        # that really do take the separate reuse path. No live-state inference.
        from test_secondary import CDMA, EMPTY, system
        from test_secondary import LTE as lte

        cases = (
            ((lte, EMPTY), (1, 0x20), 0x28),
            ((EMPTY, lte), (1, 0x20), 0x28),
            ((lte, (1, 0)), (1, 0x20), 0x28),
            ((CDMA, lte), (1, 0x20), 0x28),
            ((lte, CDMA), (2, 0x10000), 0x20),
            ((EMPTY,), (0, 0), 0x28),
            ((), (0, 0), 0x28),
        )
        for rows, state, msg in cases:
            with self.subTest(rows=rows):
                m = Activation({8: settings(1, b"APN", 2)})
                got, body = m.activate(wire=system(*rows), expected=state)
                self.assertEqual(got, msg)
                self.assertEqual((1, None) in m.reads, msg == 0x28)
                if msg == 0x28:
                    self.assertEqual(body[1], b"\1\r")
                else:
                    self.assertEqual(body[0x32], b"\1")

    def test_twelve_secondary_records_then_one_exact_match(self):
        # Synthetic population reproduces the counts only. Adding an
        # eligible 13th row changes the first proposed operation.
        from test_secondary import EMPTY, IDS, LABEL, system
        from test_secondary import LTE as lte

        entries = {
            i: settings(1, b"APN", 2) if k < 3 else settings(1, b"net", 0)
            for k, i in enumerate(IDS)
        }
        for added in (False, True):
            with self.subTest(added=added):
                if added:
                    entries[103] = self.match + tlv(0xB0, LABEL)
                m = Activation(entries)
                msg, body = m.activate(wire=system(lte, EMPTY))
                self.assertEqual(len(m.reads), 20 + int(added))
                if added:
                    self.assertEqual(msg, 0x20)
                    self.assertEqual((body[0x31], body[0x32]), (b"\6", bytes([103])))
                    m.finish(True)
                    self.assertEqual(m.links, [1])
                else:
                    self.assertEqual(msg, 0x28)
                    self.assertEqual(body[1], bytes([1, m.fallback]))
