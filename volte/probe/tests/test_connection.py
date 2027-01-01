"""Run the pinned RM-892 WDS profile selection and request builders offline.

All profile lists, names and indices live in Unicorn memory. Stop the
profile-change branch before its queue function. No device transport.
"""

import hashlib
import struct
import unittest

from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_idl import DLL, HASH, MBB, MBB_HASH, initialize, scan_bytes, static_size
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R4,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R8,
    UC_ARM_REG_R9,
    UC_ARM_REG_SP,
)

ADAPTER = 0x70000000
INPUT, TXN, BODY, INFO, OUTPUT, STRINGS = [STOP + i * 0x1000 for i in range(1, 7)]


def get(u, p):
    return int.from_bytes(u.mem_read(p, 4), "little")


def encode(msg, body):
    assert hashlib.sha256(DLL.read_bytes()).hexdigest() == HASH
    assert hashlib.sha256(MBB.read_bytes()).hexdigest() == MBB_HASH
    svc = next(s for s in scan_bytes(MBB.read_bytes()) if s["service"] == "0x1")
    t, base, pc, u, buf = initialize(DLL, MBB, b"qmi_idl_message_encode")
    off = t.get_rva_from_offset(int(svc["offset"], 16))
    ix = next(i for m, i, n in svc["reqs"] if m == msg)
    size = static_size(buf, base, off, ix)
    src, dst, n = STOP + 0x1000, STOP + 0x3000, STOP + 0x5000
    assert len(body) >= size and len(body) < 8192
    u.mem_write(src, body[:size])
    u.mem_write(SP, struct.pack("<4I", size, dst, 4096, n))
    assert call(u, pc, [base + off, 0, msg, src]) == 0
    assert get(u, n) < 4096
    return bytes(u.mem_read(dst, get(u, n)))


def decode_creation(wire):
    assert hashlib.sha256(DLL.read_bytes()).hexdigest() == HASH
    assert hashlib.sha256(MBB.read_bytes()).hexdigest() == MBB_HASH
    svc = next(s for s in scan_bytes(MBB.read_bytes()) if s["service"] == "0x1")
    t, base, pc, u, _ = initialize(DLL, MBB, b"qmi_idl_message_decode")
    off = t.get_rva_from_offset(int(svc["offset"], 16))
    src, dst = STOP + 0x1000, STOP + 0x3000
    u.mem_write(src, wire)
    u.mem_write(SP, struct.pack("<3I", len(wire), dst, 4096))
    assert call(u, pc, [base + off, 1, 0x27, src]) == 0
    return bytes(u.mem_read(dst, 24))


class Model:
    """Model just the two fragments. No live or guest radio access."""

    def __init__(self, apn, ip=0):
        u, self.base, self.traps = guest(MBB)
        self.u = u
        self.replies = []
        self.message = 0x28
        u.mem_map(ADAPTER, 0x10000)
        u.mem_write(self.base + 0x42170, word(STOP + 0x9000))
        u.mem_write(INPUT + 12, apn.encode("utf-16le") + b"\0\0")
        u.mem_write(INFO + 0x38, word(INPUT))
        u.mem_write(TXN + 0x2C, word(BODY))
        u.mem_write(ADAPTER + 0xA0, b"\x10")
        u.mem_write(ADAPTER + 0x9070, word(ip))
        u.hook_add(UC_HOOK_CODE, self.hook)

    def hook(self, u, pc, size, data):
        off = pc - self.base
        a, b, c, d = [u.reg_read(r) for r in REGS]
        rc = 0
        if off == 0x24F44:  # Synthetic 3GPP list for Get Profile List.
            assert a == ADAPTER and b == 0
            self.replies.append(0)
            u.mem_write(ADAPTER + 0x506C, word(len(self.profiles)))
            for i in range(len(self.profiles)):
                u.mem_write(ADAPTER + 0x18A4 + 56 * i, word(0) + bytes([i + 1]))
        elif off == 0x25040:  # Synthetic Get Profile Settings result.
            assert a == ADAPTER and b == 0
            self.replies.append(c)
            apn, ip = self.profiles[c - 1]
            u.mem_write(a + 0x91AC, word(1) + word(ip))
            u.mem_write(a + 0x91C5, apn.encode() + b"\0")
        elif off == 0x765C:  # Inert transaction and empty request.
            assert [a, b, c, d] == [ADAPTER, 0, self.message, 0]
            rc = TXN
        elif off == 0x1EC48:
            self.callback = True
            return
        elif off == 0x318A0:
            # Simulate absent LTEAttachAuthType.
            assert b == self.base + 0x37B60
            rc = 0xC0000034
        elif off == 0x7448:  # Stop before the queue function executes.
            assert a == ADAPTER and b == TXN and get(u, b + 0x28) == self.message
            u.emu_stop()
            return
        elif off == 0x35EA0:
            assert (a, b, c) == (ADAPTER + 0x9958, INPUT, 0x4E4)
            u.mem_write(a, bytes(u.mem_read(b, c)))
            rc = a
        elif pc in self.traps:
            fn = self.traps[pc]
            if fn in ("RtlInitUnicodeString", "RtlInitAnsiString"):
                width = 2 if fn == "RtlInitUnicodeString" else 1
                n = 0
                while b and any(u.mem_read(b + n, width)):
                    n += width
                    assert n <= 64
                u.mem_write(a, struct.pack("<HHI", n, n + width, b))
            elif fn in ("RtlAnsiStringToUnicodeString", "RtlUnicodeStringToAnsiString"):
                ins, outs = (
                    ("ascii", "utf-16le")
                    if fn.startswith("RtlAnsi")
                    else ("utf-16le", "ascii")
                )
                p = get(u, b + 4)
                n = get(u, b) & 0xFFFF
                s = bytes(u.mem_read(p, n)).decode(ins).encode(outs)
                u.mem_write(STRINGS, s + b"\0\0")
                u.mem_write(a, struct.pack("<HHI", len(s), len(s) + 2, STRINGS))
            elif fn == "RtlCompareUnicodeString":
                assert not c

                def read(p):
                    return bytes(u.mem_read(get(u, p + 4), get(u, p) & 0xFFFF))

                rc = int(read(a) != read(b))
            elif fn not in ("RtlFreeUnicodeString", "RtlFreeAnsiString"):
                raise AssertionError(fn)
        else:
            return
        u.reg_write(UC_ARM_REG_R0, rc)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def initialize_fallback(self, slot, error=0):
        # Isolate the 3GPP side of the adapter initializer, then run the
        # response handler separately on a synthetic decoded reply.
        u = self.u
        self.message = 0x27
        u.mem_write(ADAPTER + 0x883E, b"\xff" * 5)
        u.reg_write(UC_ARM_REG_R5, ADAPTER)
        u.reg_write(UC_ARM_REG_R6, self.base + 0x42170)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.emu_start(self.base + 0xF729, STOP, count=20000)
        assert u.reg_read(UC_ARM_REG_PC) == self.base + 0x7448
        raw = encode(self.message, bytes(u.mem_read(BODY, 4096)))
        wire = tlv(2, struct.pack("<HH", int(bool(error)), error))
        if not error:
            wire += tlv(1, bytes([0, slot]))
        response = decode_creation(wire)
        u.mem_write(TXN + 0x38, word(OUTPUT))
        u.mem_write(OUTPUT, response)
        self.callback = False
        call(u, self.base + 0x167C8, [ADAPTER, TXN, 0, 0])
        assert self.callback
        assert u.mem_read(ADAPTER + 0x883E, 1)[0] == (255 if error else slot)
        # Restore the caller context skipped at the queue boundary.
        u.reg_write(UC_ARM_REG_R5, ADAPTER)
        u.reg_write(UC_ARM_REG_R6, self.base + 0x42170)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.emu_start(self.base + 0xF73B, self.base + 0xF794, count=500)
        assert u.reg_read(UC_ARM_REG_PC) == self.base + 0xF794
        assert u.mem_read(ADAPTER + 0x883E, 1) == b"\xff"
        self.message = 0x28
        u.mem_write(TXN, bytes(4096))
        u.mem_write(TXN + 0x2C, word(BODY))
        u.mem_write(BODY, bytes(4096))
        return u.mem_read(ADAPTER + 0x8841, 1)[0], raw

    def select(self, profiles, fallback=None):
        self.profiles = profiles
        u = self.u
        for reg, value in [
            (UC_ARM_REG_R4, 0x8FF4),
            (UC_ARM_REG_R6, ADAPTER),
            (UC_ARM_REG_R8, INPUT),
            (UC_ARM_REG_SP, SP),
        ]:
            u.reg_write(reg, value)
        # Choose the branch that reuses the 3GPP2 value so the 3GPP
        # selector and its fallback execute without an intervening lookup.
        u.mem_write(ADAPTER + 0x8FF4, word(2))
        if fallback is not None:
            u.mem_write(ADAPTER + 0x8841, bytes([fallback]))
        u.reg_write(UC_ARM_REG_R9, 1)
        u.emu_start(self.base + 0x242A7, self.base + 0x2445C, count=20000)
        idx = u.mem_read(ADAPTER + 0x883F, 1)[0]
        stop = u.reg_read(UC_ARM_REG_PC) - self.base
        if stop == 0x2445C:
            return idx, None
        assert stop == 0x7448, hex(stop)
        return idx, encode(0x28, bytes(u.mem_read(BODY, 4096)))

    def start(self, idx, ipv6):
        u = self.u
        u.mem_write(SP, word(OUTPUT))
        assert call(u, self.base + 0x5654, [ADAPTER, 0x20, OUTPUT + 4, OUTPUT + 8]) == 0
        assert get(u, OUTPUT) == self.base + 0x1EDAD
        assert get(u, OUTPUT + 4) == 484
        u.mem_write(ADAPTER + 0x883F, bytes([idx, 1]))
        u.mem_write(TXN + 0x50, word(ipv6))
        assert call(u, get(u, OUTPUT), [ADAPTER, TXN, INFO]) == 0
        return encode(0x20, bytes(u.mem_read(BODY, 484)))


def fields(wire):
    result = {}
    while wire:
        tag, length = struct.unpack_from("<BH", wire)
        assert tag not in result and len(wire) >= length + 3
        result[tag] = wire[3 : 3 + length]
        wire = wire[3 + length :]
    return result


@unittest.skipUnless(
    MBB.is_file() and DLL.is_file(), "Prepare RM-892 client and broadband driver"
)
class ConnectionTests(unittest.TestCase):
    profiles = (("one", 0), ("two", 3))

    def test_match_by_name_and_type(self):
        for ip, name, idx in ((0, "one", 1), (3, "two", 2), (0, "ims", 2)):
            m = Model(name, ip)
            profiles = self.profiles if name != "ims" else [("one", 0), ("ims", 0)]
            self.assertEqual(m.select(profiles), (idx, None))
            self.assertEqual(m.replies, [0, 1, 2])

    def test_nonpersistent_fallback(self):
        # 2 and 3 are alternative synthetic modem replies. The input
        # list retains the created profile and its literal placeholder.
        for slot in (2, 3):
            m = Model("ims", 3)
            cached, raw = m.initialize_fallback(slot)
            self.assertEqual(
                fields(raw), {1: b"\x00", 0x11: b"\x03", 0x14: b"APN", 0x8F: b"\x00"}
            )
            self.assertEqual(cached, slot)
            current = self.profiles[: slot - 1] + (("APN", 3),)
            idx, change = m.select(current)
            self.assertEqual(idx, 255)
            self.assertEqual(fields(change)[1], bytes([0, slot]))
            self.assertEqual(fields(change)[0x14], b"ims")
        m = Model("ims", 3)
        cached, _ = m.initialize_fallback(2, error=3)
        self.assertEqual(cached, 255)

    def test_no_match(self):
        # 7 and 8 are deliberately invented. Nothing in this fixture
        # identifies the fallback slot used on a live RM-892.
        for name, ip, slot in [
            ("ims", 0, 7),
            ("ims", 0, 8),
            ("two", 0, 7),
            ("ims", 3, 7),
        ]:
            m = Model(name, ip)
            idx, raw = m.select(self.profiles, slot)
            self.assertEqual(idx, 255)
            self.assertEqual(m.replies, [0, 1, 2])
            f = fields(raw)
            self.assertEqual(f[1], bytes([0, slot]))
            self.assertEqual(f[0x14], name.encode())
            self.assertEqual(f.get(0x11), bytes([ip]) if ip else None)
            self.assertEqual(f[0x1B], b"")
            self.assertEqual(f[0x1C], b"")

    def test_explicit_apn_codec(self):
        # Counterfactual only. Feed the OEM encoder directly without the
        # connection builder or any selected profile. No modem transaction.
        for family in (4, 6):
            body = bytearray(484)
            body[0x20:0x24] = b"\x01ims"
            body[0x1C4] = 1
            body[0x1C8] = family
            self.assertEqual(
                fields(encode(0x20, bytes(body))),
                {0x14: b"ims", 0x19: bytes([family])},
            )

    def test_embedded_start(self):
        # The stock builder exercised here has a non-default origin flag.
        # Compare that field only. The trial retains its own 3GPP profile.
        from test_embedded import embedded_start
        from test_session import start

        stock = fields(Model("ims", 3).start(6, True))
        self.assertEqual(
            stock,
            {
                0x16: b"\0",
                0x19: b"\6",
                0x30: b"\1",
                0x31: b"\6",
                0x32: b"\1",
                0x35: b"\1",
            },
        )
        self.assertNotIn(0x35, fields(start(6)))
        self.assertEqual(embedded_start(6), start(6) + tlv(0x35, stock[0x35]))

    def test_call_type_depends_on_adapter_state(self):
        # Exercise the store at 0x489C2 in isolation, seeding the destination
        # with a nonzero sentinel. No assumption about later OS writes.
        m = Model("ims", 3)
        u = m.u
        u.mem_write(ADAPTER + 0x9148, word(2))
        u.reg_write(UC_ARM_REG_SP, SP)
        u.mem_write(SP + 8, word(ADAPTER))
        u.emu_start(m.base + 0x48981, m.base + 0x489C6, count=30)
        self.assertEqual(u.reg_read(UC_ARM_REG_PC), m.base + 0x489C6)
        self.assertEqual(get(u, ADAPTER + 0x9148), 0)
        initialized = fields(m.start(6, True))
        self.assertEqual(initialized[0x35], b"\1")
        other = Model("ims", 3)
        other.u.mem_write(ADAPTER + 0x9148, word(2))
        self.assertEqual(fields(other.start(6, True)), {**initialized, 0x35: b"\0"})

    def test_dual_stack_profile_family(self):
        # Same synthetic slot, PDP and APN. Compare stock Start selectors.
        from test_embedded import embedded_start
        from test_ipv4 import start4

        v4, v6 = [fields(Model("ims", 3).start(6, ip6)) for ip6 in (False, True)]
        self.assertEqual(v4, {**v6, 0x19: b"\4"})
        self.assertEqual(v6[0x19], b"\6")
        for n in (6, 17):
            self.assertEqual(fields(start4(n)), {**fields(embedded_start(n)), 0x19: v4[0x19]})

    def test_start_uses_selected_index(self):
        for ip in (4, 6):
            for slot in (1, 2):
                first = Model("one").start(slot, ip == 6)
                other = Model("ims").start(slot, ip == 6)
                self.assertEqual(first, other)
                f = fields(first)
                self.assertEqual(f[0x19], bytes([ip]))
                self.assertEqual(f[0x31], bytes([slot]))
                self.assertNotIn(0x14, f)
                self.assertEqual(f[0x32], b"\1")
