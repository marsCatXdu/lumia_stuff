"""Check two WP radio interfaces and their stock QMI serializers, offline.

All executable images are pinned by guest() or Radio(). Only an artificial
address is modeled. This module has no device, radio or network transport.
"""

import struct
import unittest

from test_arm import REGS, tlv, word
from test_callbacks import guest
from test_dm import PROXY
from test_idl import initialize, scan_bytes, static_size
from test_ril import S4 as CLIENT4
from test_ril import S800 as CLIENT8
from test_ril import Radio
from test_server import S4, S800
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R9,
    UC_ARM_REG_SP,
)


def build(kind):
    # A single fixed placeholder in an isolated VM. Stop the proxy just
    # after its 12-byte command header. No system service is available.
    vm, base, traps = guest(PROXY)
    result = []

    def hook(u, pc, size, ctx):
        if pc == base + 0x2304:
            n = int.from_bytes(
                u.mem_read(u.reg_read(UC_ARM_REG_SP) + 0x68, 4), "little"
            )
            assert n in (0x224, 0x4D8)
            result.append(bytes(u.mem_read(u.reg_read(UC_ARM_REG_R9), n)))
            u.emu_stop()
        if pc in traps:
            a, b, c, _ = [u.reg_read(reg) for reg in REGS]
            assert traps[pc] == "memcpy" and c == 528, traps[pc]
            u.mem_write(a, bytes(u.mem_read(b, c)))
            u.reg_write(UC_ARM_REG_R0, a)

    vm.hook_add(UC_HOOK_CODE, hook)
    ptr = STOP + 0x1000
    vm.mem_write(SP, word(0) + word(kind or 0) + word(0))
    vm.mem_write(
        ptr, word(528) + word(4) + bytes(8) + "0".encode("utf-16le") + bytes(510)
    )
    for reg, val in zip(REGS, [STOP + 0x3000, 0x9876, 0, ptr]):
        vm.reg_write(reg, val)
    vm.reg_write(UC_ARM_REG_SP, SP)
    vm.reg_write(UC_ARM_REG_LR, STOP | 1)
    vm.emu_start(base + (0x4485 if kind is None else 0x44D5), STOP, count=500)
    assert len(result) == 1
    return result[0]


def radio(path, data):
    """Call InitParams, ValidateParams and only the request-building path.
    Stub service lookups and ordinary (non-special) classification. The
    two character-conversion stubs only accept the fixed placeholder.
    """
    u, base, traps = guest(path)
    old = path == S4
    cmd, src, svc = [STOP + n for n in (0x1000, 0x3000, 0x4000)]
    u.mem_write(base + (0x1DD640 if old else 0x268298), word(0))
    u.mem_write(src, data)
    u.mem_write(svc + 4, word(20))
    u.mem_write(svc + 0x104, word(20))
    result = []

    def hook(vm, pc, size, ctx):
        off = pc - base
        a, b, c, d = [u.reg_read(r) for r in REGS]
        if pc in traps:
            sym = traps[pc]
            if sym in ("memcpy", "memmove"):
                u.mem_write(a, bytes(u.mem_read(b, c)))
                rc = a
            elif sym == "memset":
                u.mem_write(a, bytes([b]) * c)
                rc = a
            elif sym in ("strncmp", "_strnicmp"):
                rc = 1
            else:
                raise AssertionError(sym)
            u.reg_write(UC_ARM_REG_R0, rc)
            return
        if off in ((0x83C0, 0x8298) if old else (0xAC2C, 0xAEA8)):
            u.mem_write(b, word(svc))
            rc = 0
        elif old and off == 0x112F8:
            u.mem_write(b, word(12))
            rc = 0  # Mode other than 3.
        elif not old and off == 0xD4B28:
            rc = 0
        elif old and off == 0x7178:  # Stop before submission.
            n = int.from_bytes(u.mem_read(u.reg_read(UC_ARM_REG_SP), 4), "little")
            assert (b, c, n) == (3, 32, 376)
            result.append(bytes(u.mem_read(d, n)))
            u.emu_stop()
            return
        elif off == (0xEE718 if old else 0x1313EC):
            assert b == 1 and d == 82
            assert bytes(u.mem_read(a, 2)) == b"0\0"
            u.mem_write(c, b"0\0")
            rc = 1
        else:
            return
        u.reg_write(UC_ARM_REG_R0, rc)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    u.hook_add(UC_HOOK_CODE, hook)

    hr = call(u, base + (0xFDB4 if old else 0x12C5C), [cmd, src, len(data)])
    if hr:
        return hr, None
    assert bytes(u.mem_read(cmd + (0x34 if old else 0x54), len(data))) == data
    assert call(u, base + (0xFE58 if old else 0x12D88), [cmd]) == 0
    if old:
        u.reg_write(UC_ARM_REG_R0, cmd)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        u.emu_start(base + 0x1060D, STOP, count=20000)
        assert len(result) == 1
        return 0, result[0]
    # The 1520 has a separate FillInDialRequest function.
    assert call(u, base + 0x1382C, [cmd]) == 0
    return 0, bytes(u.mem_read(cmd + 0x7D0, 0x858))


def codec(path, mid=32, di=0, service=9):
    dll = path.with_name("qccium8960.dll" if path == S4 else "qccium8974.dll")
    table, base, entry, u, buf = initialize(dll, path, b"qmi_idl_message_encode")
    svc = next(t for t in scan_bytes(path.read_bytes()) if t["service"] == hex(service))
    off = table.get_rva_from_offset(int(svc["offset"], 16))
    ix, n = next((ix, n) for m, ix, n in svc["resps" if di else "reqs"] if m == mid)
    size = static_size(buf, base, off, ix)

    def encode(data):
        assert len(data) == size
        src, dst, ptr = STOP + 0x1000, STOP + 0x3000, STOP + 0x5000
        u.mem_write(src, data)
        u.mem_write(SP, struct.pack("<4I", size, dst, 8192, ptr))
        st = call(u, entry, [base + off, di, mid, src])
        assert st == 0
        length = int.from_bytes(u.mem_read(ptr, 4), "little")
        assert length <= n <= 8192
        return bytes(u.mem_read(dst, length))

    return size, encode


def adapt_fixture(legacy):
    # A deliberately narrow offline experiment. Only accept this test's
    # 376-byte fixture. No live input, arbitrary destinations or media offers.
    assert legacy == b"0" + bytes(81) + bytes([1]) + bytes(293)
    data = bytearray(legacy)
    data[0x124] = 1
    data[0x128:0x12C] = word(6)
    data[0x15D] = 1
    data[0x160:0x168] = word(3) + word(0)
    return bytes(data)


@unittest.skipUnless(
    all(f.is_file() for f in [PROXY, S4, S800, CLIENT4, CLIENT8]),
    "Prepare both radio libraries, clients and the 925 proxy",
)
class DialTypes(unittest.TestCase):
    def test_windows_shapes_and_voice_roundtrip(self):
        legacy = build(None)
        ims = build(8)
        self.assertEqual(legacy[:12], word(3) + word(0x31) + word(0x9876))
        self.assertEqual(ims[: len(legacy)], legacy)
        self.assertEqual((len(legacy), len(ims)), (548, 1240))
        self.assertEqual(ims[548:556], word(8) + word(0))
        self.assertEqual(radio(S4, ims[12:]), (0x80070057, None))
        self.assertEqual(radio(S800, legacy[12:]), (0x80070057, None))
        s4 = Radio(CLIENT4)
        s8 = Radio(CLIENT8)
        size4, enc4 = codec(S4)
        size8, enc8 = codec(S800)
        self.assertEqual((size4, size8), (376, 2136))
        base = tlv(1, b"0") + tlv(16, b"\0")
        audio = tlv(24, word(3) + word(0))
        _, source = radio(S4, legacy[12:])
        self.assertEqual(enc4(source), base)
        for typ, route in [(0, 1), (1, 9), (8, 6)]:
            hr, out = radio(S800, build(typ)[12:])
            self.assertEqual(hr, 0)
            wire = base + tlv(22, word(route)) + (audio if typ != 1 else b"")
            self.assertEqual(enc8(out), wire)
            self.assertEqual(s8.decode(9, 0, 32, wire, size8), out)
            small = s4.decode(9, 0, 32, wire, size4)
            self.assertEqual(enc4(small), wire)
            if typ == 8:
                self.assertEqual(small, adapt_fixture(source))
                self.assertEqual(enc4(adapt_fixture(source)), wire)

    def test_field_query_format(self):
        # Use the newer VOICE table to verify the common metadata format.
        # The 925 VOICE table has no entry for message 0x1F.
        r = Radio(CLIENT8)
        n, encode = codec(S800, 31)
        self.assertEqual(n, 2)
        for mid in (32, 47, 65):
            payload = struct.pack("<H", mid)
            self.assertEqual(encode(payload), tlv(1, payload))
        n, encode = codec(S800, 31, 1)
        self.assertEqual(n, 128)
        data = bytearray(n)
        data[8] = 1
        data[12:16] = word(2)
        data[16:18] = bytes([65, 1])
        data[48] = 1
        data[52:56] = word(1)
        data[56] = 1
        wire = tlv(2, bytes(4)) + tlv(16, bytes([2, 65, 1])) + tlv(17, bytes([1, 1]))
        self.assertEqual(encode(bytes(data)), wire)
        self.assertEqual(r.decode(9, 1, 31, wire, n), data)
