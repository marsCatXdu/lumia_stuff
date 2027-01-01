"""Pinned RM-892 miniport experiments with synthetic WDS events and OIDs.

Run the indication decoder, response dispatcher and part of the link worker
in ARM memory. Model synchronization and the WDS queue. Never open NDIS,
send a modem command or touch a host network interface.
"""

import struct
import unittest

import pefile
from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_config import WWAN, generic, wide
from test_connection import (
    ADAPTER,
    BODY,
    INFO,
    INPUT,
    OUTPUT,
    TXN,
    Model,
    encode,
    fields,
    get,
)
from test_idl import DLL, MBB, scan_bytes
from test_session import STOP as SESSION_HANDLE
from test_status import OK, error
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R8,
    UC_ARM_REG_SP,
)

CONNECTED = tlv(1, b"\2\0") + tlv(0x12, b"\4")
ADDRESS = b"\x35\x02\x00\xc0"  # WDS integer for TEST-NET-1, 192.0.2.53.
RUNTIME = OK + tlv(0x1E, ADDRESS)
WIRE, RESPONSE = ADAPTER + 0xB000, ADAPTER + 0xC000
OID_WWAN_CONNECT = 0x0E01010C
NDIS_STATUS_LINK_STATE = 0x40010017
PACKET, COMPLETION, SETTINGS = 0x8D34, 0x9060, 0x8EF8


def from_provider(proto, record=None):
    """Convert a synthetic CM version-2 cellular block to the connect body."""
    u, base, traps = guest(WWAN)
    src, dst = STOP + 0x1000, STOP + 0x2000
    if record is not None:
        assert len(record) == 0x2C0 and record[0x29C:0x2A0] == word(proto)
        u.mem_write(src, record)
    else:
        u.mem_write(src, word(2))
        u.mem_write(src + 12, wide("ims"))
        u.mem_write(src + 0x29C, word(proto))

    def helper(vm, pc, size, ctx):
        if pc not in traps:
            return
        a, b, c, d = [vm.reg_read(r) for r in REGS]
        name = traps[pc]
        if name == "memset":
            assert not b and c == 0x4E4
            vm.mem_write(a, bytes(c))
            ret = a
        elif name == "wcslen":
            assert not any(vm.mem_read(a, 2))
            ret = 0
        else:
            ret = generic(vm, name, a, b, c, d)
        vm.reg_write(UC_ARM_REG_R0, ret)

    u.hook_add(UC_HOOK_CODE, helper)
    if not call(u, base + 0x1FDA4, [dst, src, 0x2C0, 0]):
        return None
    return bytes(u.mem_read(dst, 0x4E4))


class Publication(Model):
    def __init__(self):
        super().__init__("ims", 1)
        svc = next(s for s in scan_bytes(MBB.read_bytes()) if s["service"] == "0x1")
        self.wds = self.base + pefile.PE(str(MBB)).get_rva_from_offset(
            int(svc["offset"], 16)
        )
        self.events = set()
        self.waits = []
        self.links = []
        self.queries = []
        u = self.u
        u.mem_write(ADAPTER + 0x8C34, word(OUTPUT + 32))
        u.mem_write(OUTPUT + 32, word(self.wds))
        u.mem_write(ADAPTER + 0x380, word(3))  # Model an idle adapter.
        u.mem_write(ADAPTER + 0x8E8C, b"\1")  # Enable address copy in this fixture.
        u.mem_write(ADAPTER + 0x8874, word(0x1234))
        u.mem_write(INFO + 0x18, word(OID_WWAN_CONNECT))
        u.mem_write(INFO + 0xBC, word(OUTPUT + 128))
        u.mem_write(INFO + 0xC8, word(INFO + 0xC8) * 2)
        # Use the real wait-object ordering for the worker, including
        # slot 2 (IPv4) and slot 3 (IPv6). Stop before unrelated setup.
        u.mem_write(SP + 8, word(ADAPTER))
        u.reg_write(UC_ARM_REG_SP, SP)
        u.emu_start(self.base + 0x4885B, self.base + 0x48892, count=40)
        assert get(u, ADAPTER + 0x8DDC) == ADAPTER + PACKET

    def hook(self, u, pc, size, data):
        off = pc - self.base
        a, b, c, d = [u.reg_read(r) for r in REGS]
        ret = 0
        if off == 0x1027A:
            # Return from the IP helper on error. Stop before unrelated work.
            assert a == 0xC0000001
            u.emu_stop()
            return
        if off == 0x36AD4:
            assert (c < 0x3000 or (a == RESPONSE and c <= 0x4000)) and b == 0
            u.mem_write(a, bytes(c))
            ret = a
        elif off == 0x35EA0:
            assert c <= 0x3000
            u.mem_write(a, bytes(u.mem_read(b, c)))
            ret = a
        elif off == 0x765C:
            assert (a, b, c, d) == (ADAPTER, 0, 0x2D, 0)
            u.mem_write(TXN, bytes(256))
            u.mem_write(TXN + 0x2C, word(BODY))
            u.mem_write(BODY, bytes(8))
            ret = TXN
        elif off == 0x7448:
            assert a == ADAPTER and b == TXN and get(u, b + 0x28) == 0x2D
            assert u.reg_read(UC_ARM_REG_LR) == self.base + 0x1D62B
            self.queries.append(bytes(u.mem_read(BODY, 8)))
            u.emu_stop()
            return
        elif pc in self.traps:
            name = self.traps[pc]
            if name == "KeSetEvent":
                self.events.add(a - ADAPTER)
            elif name == "KeClearEvent":
                self.events.discard(a - ADAPTER)
            elif name == "KeWaitForMultipleObjects":
                assert a == 7 and c == 1 and b == ADAPTER + 0x8DD4
                ret = next(
                    i for i in range(a) if get(u, b + 4 * i) - ADAPTER in self.events
                )
            elif name == "KeWaitForSingleObject":
                if a >= ADAPTER:
                    key = a - ADAPTER
                    assert key in (COMPLETION, SETTINGS)
                    ret = 0 if key in self.events else 0x102
                    self.waits.append((key, ret))
                else:
                    assert SP - 1024 <= a < SP  # local short delay
                    ret = 0x102
            elif name == "NdisMIndicateStatusEx":
                assert a == 0x1234 and get(u, b + 4) == a
                assert get(u, b + 12) == NDIS_STATUS_LINK_STATE
                assert get(u, b + 32) == 40
                body = get(u, b + 28)
                assert u.mem_read(body, 4) == b"\x80\x01\x28\0"
                self.links.append(get(u, body + 4))
            elif name not in (
                "KeAcquireSpinLockRaiseToDpc",
                "KeReleaseSpinLock",
                "KeInitializeEvent",
            ):
                return super().hook(u, pc, size, data)
        else:
            return super().hook(u, pc, size, data)
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def decode_reply(self, msg, wire):
        # The kernel driver has its own IDL decoder. Feed it wire bytes
        # before invoking the driver's ordinary response dispatch table.
        u = self.u
        u.mem_write(WIRE, wire)
        u.mem_write(SP, struct.pack("<III", len(wire), RESPONSE, 0x4000))
        assert call(u, self.base + 0x33DE0, [self.wds, 1, msg, WIRE]) == 0
        u.mem_write(TXN + 0x28, word(msg))
        u.mem_write(TXN + 0x38, word(RESPONSE))

    def response(self, msg, wire, info=0):
        self.decode_reply(msg, wire)
        call(self.u, self.base + 0x167C8, [ADAPTER, TXN, info, 0])

    def indicate(self):
        u = self.u
        u.mem_write(WIRE, CONNECTED)
        u.mem_write(SP, word(0))  # IPv4 client
        call(u, self.base + 0x169F8, [ADAPTER, 0x22, WIRE, len(CONNECTED)])
        assert get(u, ADAPTER + 0x9048) == 2 and PACKET in self.events

    def worker(self, runtime=RUNTIME):
        u = self.u
        for reg, value in (
            (UC_ARM_REG_SP, SP),
            (UC_ARM_REG_R5, ADAPTER),
            (UC_ARM_REG_R6, self.base + 0x42170),
        ):
            u.reg_write(reg, value)
        # Start at the event wait. Stop at the common loop tail or WDS queue.
        u.emu_start(self.base + 0xFF51, self.base + 0x103B4, count=50000)
        if u.reg_read(UC_ARM_REG_PC) == self.base + 0x7448:
            # Complete the modeled queue synchronously on a saved worker
            # stack. Keep the adapter and events shared between callbacks.
            ctx = u.context_save()
            stack = bytes(u.mem_read(SP - 0x1000, 0x1100))
            if runtime is not None:
                self.response(0x2D, runtime)
            u.mem_write(SP - 0x1000, stack)
            u.context_restore(ctx)
            u.reg_write(UC_ARM_REG_R0, 0)
            u.emu_start(self.base + 0x1D62B, self.base + 0x105CC, count=50000)
            assert u.reg_read(UC_ARM_REG_PC) - self.base in (0x1027A, 0x105CC)
        else:
            assert u.reg_read(UC_ARM_REG_PC) == self.base + 0x103B4


@unittest.skipUnless(MBB.is_file() and DLL.is_file(), "Prepare the pinned 925 binaries")
class LinkTests(unittest.TestCase):
    def test_indication_alone(self):
        m = Publication()
        m.indicate()
        self.assertEqual(m.events, {PACKET})
        m.worker()
        self.assertEqual(m.waits, [(COMPLETION, 0x102)])
        self.assertFalse(m.queries or m.links)

    def test_driver_response_without_oid(self):
        m = Publication()
        m.start(6, False)
        m.response(0x20, OK + SESSION_HANDLE)
        self.assertNotIn(COMPLETION, m.events)
        m.indicate()
        m.worker()
        self.assertEqual(m.waits, [(COMPLETION, 0x102)])
        self.assertFalse(m.queries or m.links)

    def test_driver_connect(self):
        m = Publication()
        m.start(6, False)
        self.assertEqual(get(m.u, ADAPTER + 0x380), 1)
        m.response(0x20, OK + SESSION_HANDLE, INFO)
        self.assertEqual(m.events, {COMPLETION})
        self.assertEqual(get(m.u, ADAPTER + 0x380), 2)
        m.indicate()
        m.worker()
        self.assertEqual(m.waits, [(COMPLETION, 0), (SETTINGS, 0)])
        self.assertEqual(len(m.queries), 1)
        self.assertEqual(encode(0x2D, m.queries[0]), tlv(16, word(0x310)))
        self.assertEqual(m.u.mem_read(ADAPTER + 0x8E9C, 4), ADDRESS[::-1])
        self.assertEqual(m.links, [1])

    def test_settings_required(self):
        for reply in (None, error(15), OK):
            m = Publication()
            m.start(6, False)
            m.response(0x20, OK + SESSION_HANDLE, INFO)
            m.indicate()
            m.worker(reply)
            self.assertEqual(len(m.queries), 1)
            self.assertFalse(m.links)

    @unittest.skipUnless(WWAN.is_file(), "Prepare the pinned 925 cellular provider")
    def test_provider_ip_types(self):
        for proto in range(3):
            raw = from_provider(proto)
            self.assertEqual(raw[:4], bytes.fromhex("8002e404"))
            self.assertEqual(raw[12:20], wide("ims"))
            self.assertEqual(raw[0x4E0:], word(proto + 1))
        self.assertIsNone(from_provider(3))

    @unittest.skipUnless(WWAN.is_file(), "Prepare the pinned 925 cellular provider")
    def test_ipv4_slot_selection(self):
        # Four synthetic placeholders mirror the observed slot classes.
        # Model the revision 2 IP type field in the Windows connect input.
        for ip_type, pdp, reuse in [(1, 3, False), (1, 0, True), (3, 3, True)]:
            for cached in (2, 5):
                m = Model("")
                u = m.u
                u.mem_write(INPUT, from_provider(ip_type - 1))
                # Supply the activation command at the modeled OID boundary.
                u.mem_write(INPUT + 8, word(1))
                u.reg_write(UC_ARM_REG_SP, SP)
                u.reg_write(UC_ARM_REG_R8, INPUT)
                u.reg_write(UC_ARM_REG_R6, ADAPTER)
                u.emu_start(m.base + 0x24207, m.base + 0x242A2, count=150)
                self.assertEqual(get(u, ADAPTER + 0x9070), ip_type)
                self.assertEqual(u.mem_read(ADAPTER + 0x9074, 8), wide("ims"))
                profiles = [("net", 0)] + [("APN", 3)] * 4 + [("ims", pdp)]
                idx, change = m.select(profiles, cached)
                self.assertEqual(m.replies, [0, 1, 2, 3, 4, 5, 6])
                if reuse:
                    self.assertEqual((idx, change), (6, None))
                else:
                    self.assertEqual(idx, 255)
                    attempted = fields(change)
                    self.assertEqual(attempted[1], bytes([0, cached]))
                    self.assertEqual(attempted[0x11], b"\0")
                    self.assertEqual(attempted[0x14], b"ims")
