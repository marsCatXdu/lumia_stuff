"""Validate read selectors and reply layouts with the RM-892 ARM encoder."""

import hashlib
import struct
import sys
import unittest
from pathlib import Path

from test_arm import REGS, RUNTIME, SELECTOR, TTY, response, tlv, word
from test_status import status_response
from test_stock import DLL, HASH, ROOT
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

sys.path.insert(0, str(ROOT))
from replay.replay import initialize, scan_bytes, static_size

RADIO = Path(DLL).with_name("WMRil.dll")
RADIO_HASH = "ba6558c9cdba041964c5b0ea5644d47da88e3145e753d0cb8685b34f8616c0dd"


MBB = DLL.with_name("qcmbb8960.sys")
MBB_HASH = "3516f5d238613748dbb4e08552d664e8098b5396369c1905d1351b855d9c9f1c"


def voice_cases():
    return [
        (9, 0, 0x41, bytes(16) + b"\1\1", SELECTOR),
        (9, 0, 0x41, bytes(6) + b"\1\1" + bytes(10), TTY),
        (9, 0, 0x41, bytes(6) + b"\1\1" + bytes(8) + b"\1\1", TTY + SELECTOR),
        (9, 1, 0x41, bytes(68) + struct.pack("<II", 1, 3), response(9, 0x41, SELECTOR)),
        (
            9,
            1,
            0x41,
            bytes(32) + struct.pack("<II", 1, 1) + bytes(28) + struct.pack("<II", 1, 3),
            response(9, 0x41, TTY + SELECTOR),
        ),
    ]


def system_case(size):
    # Only the four fields representing LTE 2, V/I/D 1/1/3.
    body = bytearray(size)
    for offset, value in [
        (0x40, 1),
        (0x44, 2),
        (0x48, 2),
        (0x4C, 1),
        (0x1FC, 1),
        (0x1FD, 1),
        (0x2A0, 1),
        (0x2A1, 1),
        (0x2A2, 1),
        (0x2A4, 3),
    ]:
        body[offset] = value
    wire = (
        tlv(2, bytes(4))
        + tlv(0x14, bytes([2, 2, 1]))
        + tlv(0x21, b"\1")
        + tlv(0x29, b"\1")
        + tlv(0x2A, word(3))
    )
    return (3, 1, 0x4D, bytes(body), wire)


@unittest.skipUnless(
    DLL.is_file() and RADIO.is_file(), "Prepare the two 925 DLLs first"
)
class StockLayouts(unittest.TestCase):
    def test_wmril(self):
        # Bodyless calls go through QCCI raw send (test_controls), not
        # the typed encoder. The 925 service table has no fields to encode.
        (wms,) = (s for s in scan_bytes(RADIO.read_bytes()) if s["service"] == "0x5")
        self.assertIn((0x5C, 0), [(m, n) for m, _, n in wms["reqs"]])
        cases = voice_cases() + [
            system_case(868),
            (
                3,
                1,
                0x24,
                struct.pack("<6I", 1, 2, 1, 2, 1, 8) + bytes(1500 - 24),
                status_response(3, 0x24, b""),
            ),
            (
                5,
                1,
                0x48,
                struct.pack("<IIBBBxII", 0, 0, 1, 1, 1, 0, 1),
                status_response(5, 0x48, b""),
            ),
            (5, 1, 0x4A, struct.pack("<4I", 0, 0, 1, 4), status_response(5, 0x4A, b"")),
            (
                5,
                1,
                0x51,
                struct.pack("<6I", 0, 0, 1, 1, 1, 2),
                status_response(5, 0x51, b""),
            ),
            (
                5,
                1,
                0x5C,
                struct.pack("<IIBBBxI", 0, 0, 1, 1, 1, 3),
                tlv(2, bytes(4)) + tlv(0x10, b"\1") + tlv(0x11, word(3)),
            ),
            (3, 1, 0x73, struct.pack("<QQQQ", 0, 1, 8, 3), response(3, 0x73)),
        ]
        self.encode_cases(RADIO, RADIO_HASH, cases)

    def test_host_lookup_error_width(self):
        # Host lookup only. The handset server may use another error mapping.
        self.assertEqual(hashlib.sha256(DLL.read_bytes()).hexdigest(), HASH)
        self.assertEqual(hashlib.sha256(RADIO.read_bytes()).hexdigest(), RADIO_HASH)
        (svc,) = (s for s in scan_bytes(RADIO.read_bytes()) if s["service"] == "0x12")
        table, base, entry, cpu, _ = initialize(DLL, RADIO)
        address = base + table.get_rva_from_offset(int(svc["offset"], 16))
        for mid, expected in ((0x25, 0), (0x29, 0), (0x37, -43), (0x1E, -43)):
            for reg, value in zip(REGS, [address, 0, mid, 0x60008200]):
                cpu.reg_write(reg, value)
            cpu.reg_write(UC_ARM_REG_SP, 0x60008000)
            cpu.reg_write(UC_ARM_REG_LR, 0x60000001)
            cpu.emu_start(entry, 0x60000000, count=20000)
            self.assertEqual(cpu.reg_read(UC_ARM_REG_PC), 0x60000000)
            rc = cpu.reg_read(UC_ARM_REG_R0)
            self.assertEqual(rc, expected & 0xFFFFFFFF)
            if expected:
                self.assertEqual(rc & 0xFF, 213)
                self.assertNotEqual(rc & 0xFFFF, 213)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_broadband(self):
        # Only use data from the driver. No kernel code is executed.
        self.assertEqual(hashlib.sha256(MBB.read_bytes()).hexdigest(), MBB_HASH)
        services = {int(s["service"], 16): s for s in scan_bytes(MBB.read_bytes())}
        self.assertNotIn(0x73, [m for m, _, _ in services[3]["reqs"]])
        self.assertIn(0x34, [m for m, _, _ in services[3]["reqs"]])
        self.assertNotIn(0x1E, [m for m, _, _ in services[1]["reqs"]])
        bearer = bytearray(8712)
        for location in (
            0x44,
            0x1DC,
            0x1DD,
            0x1DE,
            0x1E0,
            0x20B8,
            0x20B9,
            0x20C0,
            0x20C4,
        ):
            bearer[location] = 1
        bearer[0x45:0x48] = b"ImS"
        bearer[0x1E4:0x1E8] = b"1234"
        bearer[0x20C8:0x20D8] = b"PRIVATE-PROXY-IP"
        cases = voice_cases() + [
            system_case(844),
            (
                5,
                1,
                0x48,
                struct.pack("<IIBBBxII", 0, 0, 1, 1, 1, 0, 1),
                status_response(5, 0x48, b""),
            ),
            (5, 1, 0x4A, struct.pack("<4I", 0, 0, 1, 4), status_response(5, 0x4A, b"")),
            (
                1,
                1,
                0x85,
                bytes(8)
                + b"\1ImS"
                + bytes(148)
                + struct.pack("<II", 1, 2)
                + bytes([1, 1, 0, 0]),
                status_response(1, 0x85, b""),
            ),
            (
                3,
                1,
                0x34,
                bytes(64) + struct.pack("<II", 1, 2) + bytes(112),
                response(3, 0x34),
            ),
            (1, 0, 0x2D, struct.pack("<II", 1, 0x10C08), RUNTIME),
            (1, 1, 0x2D, bytes(bearer), response(1, 0x2D)),
        ]
        self.encode_cases(MBB, MBB_HASH, cases)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_profile_layouts(self):
        # Validate both directions with the S4 table and encoder. Only
        # synthetic profile labels, flags and access point names are used.
        from test_profiles import FAIL, OK, P2, REQUESTS

        cases = [
            (1, 0, msg, struct.pack("<II", int(i == 0), i), payload)
            for i, (msg, payload) in enumerate(REQUESTS)
        ]
        names = bytearray(14300)
        names[:4] = word(2)
        names[8:10] = b"\1x"
        names[64:66] = b"\2y"
        cases.append((1, 1, 0x2A, bytes(names), tlv(1, b"\2\0\1\1x\0\2\1y") + OK))
        settings = bytearray(1984)
        settings[60] = 1
        settings[64] = 3
        settings[84:88] = b"\1iMs"
        settings[672:674] = b"\1\1"
        settings[680:684] = b"\1\0\1\1"
        settings[984:986] = b"\1\0"
        cases.append((1, 1, 0x2B, bytes(settings), P2))
        # The optional profile label and the APN have distinct tags.
        label = bytearray(1984)
        label[8:12] = b"\1ims"
        cases.append((1, 1, 0x2B, bytes(label), OK + tlv(0x10, b"ims")))
        failure = bytearray(1984)
        failure[:8] = struct.pack("<II", 1, 81)
        failure[1974:1980] = struct.pack("<HI", 1, 5)
        cases.append((1, 1, 0x2B, bytes(failure), FAIL))
        self.encode_cases(MBB, MBB_HASH, cases)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_roles_layouts(self):
        from test_profiles import OK

        # 3GPP defaults and LTE attach use different PDP enumerations.
        default = bytearray(1984)
        default[60], default[64] = 1, 3
        default[84:88] = b"\1ims"
        attach = bytearray(172)
        attach[8:12] = b"\1ims"
        attach[160:172] = struct.pack("<IIBBxx", 1, 2, 1, 1)
        cases = [
            (1, 0, 0x49, bytes(8), tlv(1, bytes(2))),
            (1, 1, 0x49, bytes([2]) + bytes(19), tlv(1, b"\2") + OK),
            (1, 0, 0x2C, bytes(4), tlv(1, b"\0")),
            (1, 1, 0x2C, bytes(default), OK + tlv(0x11, b"\3") + tlv(0x14, b"ims")),
            (1, 0, 0x85, b"", b""),
            (
                1,
                1,
                0x85,
                bytes(attach),
                OK + tlv(0x10, b"ims") + tlv(0x11, b"\2") + tlv(0x12, b"\1"),
            ),
        ]
        self.encode_cases(MBB, MBB_HASH, cases)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_link_settings(self):
        current = bytearray(8712)
        current[0x1C0] = current[0x20B0] = current[0x20B8] = 1
        current[0x1C8], current[0x20B4], current[0x20B9] = 5, 6, 1
        ok = tlv(2, bytes(4))
        wire = ok + tlv(0x1F, b"\0\5") + tlv(0x2B, b"\6") + tlv(0x2C, b"\1")
        cases = [
            (1, 0, 0x22, b"", b""),
            (1, 1, 0x22, word(2) + bytes(8), tlv(1, b"\2") + ok),
            (1, 0, 0x2D, word(1) + word(0x18001), tlv(0x10, word(0x18001))),
            (1, 1, 0x2D, bytes(current), wire),
        ]
        self.encode_cases(MBB, MBB_HASH, cases)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_proxy_settings(self):
        # Check the complete 0.23 mask and two name records against the
        # original encoder. Each name length on the wire is two bytes.
        current = bytearray(8712)
        for flag in (0x1C0, 0x1DC, 0x1DE, 0x234, 0x20B0, 0x20B8, 0x20C0):
            current[flag] = 1
        current[0x1C8], current[0x20B4] = 1, 4
        current[0x1E0], current[0x238], current[0x20C4] = 1, 2, 1
        current[0x1E4:0x1E8] = b"ABCD"
        current[0x23C:0x23F] = b"one"
        current[0x33D:0x340] = b"two"
        current[0x20C8:0x20D8] = b"PRIVATE-PROXY-IP"
        wire = (
            tlv(2, bytes(4))
            + tlv(0x1F, b"\0\1")
            + tlv(0x22, b"\0")
            + tlv(0x23, b"\1ABCD")
            + tlv(0x24, b"\2\3\0one\3\0two")
            + tlv(0x2B, b"\4")
            + tlv(0x2C, b"\0")
            + tlv(0x2E, b"\1PRIVATE-PROXY-IP")
        )
        self.encode_cases(
            MBB,
            MBB_HASH,
            [
                (1, 0, 0x2D, word(1) + word(0x19C01), tlv(16, word(0x19C01))),
                (1, 1, 0x2D, bytes(current), wire),
            ],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_session_layouts(self):
        # These structures go through the original ARM encoder. Compare its
        # wire output to the fixtures checked on the executing trial app.
        from test_session import (
            CREATE,
            ERROR,
            HANDLE,
            LABEL,
            OK,
            PROFILE,
            RUNTIME,
            STOP,
            V6,
            slot,
            start,
        )

        new = bytearray(1976)
        new[4] = 1
        new[5:18] = LABEL
        new[0x38], new[0x3C] = 1, 3
        new[0x50:0x54] = b"\1ims"
        new[0x29C:0x29E] = new[0x2A6:0x2A8] = b"\1\1"
        new[0x3E8] = 1  # persistence valid, requested value zero
        get = bytearray(1984)
        get[8 : 8 + 0x3E4] = new[4 : 4 + 0x3E4]
        dial = bytearray(484)
        dial[0x20:0x24] = b"\1ims"
        dial[0x1C4], dial[0x1C8] = 1, 6
        dial[0x1CE:0x1D0] = b"\1\6"
        index = word(0) + word(6)
        failure = struct.pack("<8I", 0, 1, 14, 1, 2, 1, 6, 27)
        current = bytearray(8712)
        ip = b"PRIVATE-ADDRESS!\x40"
        current[0x114C:0x115E] = b"\1" + ip
        self.encode_cases(
            MBB,
            MBB_HASH,
            [
                (1, 0, 0x27, bytes(new), CREATE),
                (1, 1, 0x27, index + bytes(16), slot(6) + OK),
                (1, 0, 0x2B, index, slot(6)),
                (1, 1, 0x2B, bytes(get), OK + PROFILE),
                (1, 0, 0x29, index, slot(6)),
                (1, 1, 0x29, bytes(16), OK),
                (1, 0, 0x4D, word(6), V6),
                (1, 0, 0x20, bytes(dial), start(6)),
                (1, 1, 0x20, HANDLE + bytes(28), STOP + OK),
                (1, 1, 0x20, failure, tlv(1, bytes(4)) + ERROR),
                (1, 0, 0x21, HANDLE + bytes(4), STOP),
                (1, 1, 0x21, bytes(8), OK),
                (1, 0, 0x2D, word(1) + word(0x19D09), RUNTIME),
                (1, 1, 0x2D, bytes(current), OK + tlv(0x25, ip)),
            ],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_embedded_layouts(self):
        from test_embedded import GPP, embedded_start, limits, record
        from test_session import UNKNOWN_CAUSE

        # Obtain wire bytes independently from the factory ARM codec.
        dial = bytearray(484)
        dial[0x20:0x24] = b"\1ims"
        dial[0x1C4], dial[0x1C8] = 1, 6
        dial[0x1CE:0x1D0] = b"\1\6"
        dial[0x1DC], dial[0x1E0] = 1, 1
        cause = struct.pack("<8I", 0, 1, 14, 1, 1, 1, 2, 204)
        data = bytearray(1360)
        data[8] = 1
        cases = [
            (1, 0, 0x20, bytes(dial), embedded_start(6)),
            (1, 1, 0x20, cause, tlv(1, bytes(4)) + UNKNOWN_CAUSE),
            (1, 0, 0x6C, word(0), GPP),
            (1, 1, 0x6C, bytes(data), limits()),
        ]
        data[12] = 2
        data[16] = 1
        data[20:24] = word(205)
        data[28], data[32:35] = 3, b"ims"
        data[0xB9] = 1
        data[0xC0:0xC4] = word(1000)
        data[0xC4], data[0xC8:0xCB] = 3, b"foo"
        wire = limits(record(b"ims", v4=1, t4=205), record(b"foo", v6=1, t6=1000))
        cases.append((1, 1, 0x6C, bytes(data), wire))
        self.encode_cases(MBB, MBB_HASH, cases)

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_ipv4_session_layouts(self):
        from test_ipv4 import ADDRESS, PROXY, V4, start4
        from test_session import OK, V6

        dial = bytearray(484)
        dial[0x20:0x24] = b"\1ims"
        dial[0x1C4], dial[0x1C8] = 1, 4
        dial[0x1CE:0x1D0] = b"\1\6"
        dial[0x1DC], dial[0x1E0] = 1, 1
        current = bytearray(8712)
        current[0x1BB:0x1C0] = b"\1" + ADDRESS
        current[0x1DE], current[0x1E0] = 1, 1
        current[0x1E4:0x1E8] = PROXY
        current[0x20B0], current[0x20B4] = 1, 4
        wire = OK + tlv(0x1E, ADDRESS) + tlv(0x23, b"\1" + PROXY) + tlv(0x2B, b"\4")
        self.encode_cases(
            MBB,
            MBB_HASH,
            [
                (1, 0, 0x4D, word(4), V4),
                (1, 0, 0x4D, word(6), V6),
                (1, 0, 0x20, bytes(dial), start4(6)),
                (1, 0, 0x2D, word(1) + word(0x19D01), tlv(16, word(0x19D01))),
                (1, 1, 0x2D, bytes(current), wire),
            ],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_ipv4_only_profile(self):
        from test_ipv4_only import CREATE, LABEL, PROFILE
        from test_session import OK

        # Explicit PDP type zero still needs its validity byte on the wire.
        new = bytearray(1976)
        new[4] = 1
        new[5:18] = LABEL
        new[0x38], new[0x3C] = 1, 0
        new[0x50:0x54] = b"\1ims"
        new[0x29C:0x29E] = new[0x2A6:0x2A8] = b"\1\1"
        new[0x3E8] = 1
        reply = bytearray(1984)
        reply[8 : 8 + 0x3E4] = new[4 : 4 + 0x3E4]
        self.encode_cases(
            MBB, MBB_HASH,
            [(1, 0, 0x27, bytes(new), CREATE), (1, 1, 0x2B, bytes(reply), OK + PROFILE)],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_secondary_profile(self):
        from test_secondary import (
            APN,
            CREATE,
            EMPTY,
            FIELDS,
            LABEL,
            LTE,
            OK,
            slot,
            system,
        )

        # Assign fields in the stock IDL structures independently of the
        # raw app requests. The PDN label differs from the profile name.
        new = bytearray(1976)
        new[:4] = word(1)
        new[0x3E8] = 1
        new[0x532] = 1
        new[0x533 : 0x533 + len(APN)] = APN
        new[0x5CA] = 1
        new[0x71A] = 1
        new[0x71B : 0x71B + len(LABEL)] = LABEL
        read = bytearray(1984)
        for offset, length in [
            (0x532, len(APN) + 1),
            (0x5CA, 6),
            (0x71A, len(LABEL) + 1),
        ]:
            read[offset + 4 : offset + length + 4] = new[offset : offset + length]
        ident = word(1) + word(103)
        state = bytearray(0xD4)
        state[8] = 1
        state[16:20] = word(2)
        state[20:44] = struct.pack("<6I", *LTE, 0, *EMPTY, 0)
        self.encode_cases(
            MBB,
            MBB_HASH,
            [
                (1, 0, 0x27, bytes(new), CREATE),
                (1, 0, 0x2B, ident, slot(103)),
                (1, 0, 0x29, ident, slot(103)),
                (1, 1, 0x2B, bytes(read), OK + FIELDS),
                (1, 1, 0x6B, bytes(state), system(LTE, EMPTY)),
            ],
        )

    @unittest.skipUnless(MBB.is_file(), "Prepare the mobile broadband driver first")
    def test_paired_creates(self):
        from test_paired import CREATE, A, B

        # Construct both typed inputs in the stock encoder layout. Here the
        # APN is identical across technologies and the ownership labels differ.
        a, b = bytearray(1976), bytearray(1976)
        a[4], a[5:18], a[0x38] = 1, A, 1
        a[0x50:0x54] = b"\1ims"
        a[0x29C:0x29E] = a[0x2A6:0x2A8] = b"\1\1"
        a[0x3E8] = b[0x3E8] = 1
        b[:4] = word(1)
        b[0x532:0x536] = b"\1ims"
        b[0x5CA] = b[0x71A] = 1
        b[0x71B:0x728] = B
        self.encode_cases(
            MBB, MBB_HASH,
            [(1, 0, 0x27, bytes(a), CREATE[0]), (1, 0, 0x27, bytes(b), CREATE[1])],
        )

    def encode_cases(self, source, digest, cases):
        self.assertEqual(hashlib.sha256(DLL.read_bytes()).hexdigest(), HASH)
        self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(), digest)
        services = {int(s["service"], 16): s for s in scan_bytes(source.read_bytes())}
        table, base, entry, cpu, buf = initialize(
            DLL, source, b"qmi_idl_message_encode"
        )
        stop, sp, output, src, dst = (
            0x60000000,
            0x60008000,
            0x60008200,
            0x60008800,
            0x6000C000,
        )

        for sid, direction, mid, data, expected in cases:
            obj = services[sid]
            offset = table.get_rva_from_offset(int(obj["offset"], 16))
            key = ("reqs", "resps")[direction]
            index = next(i for m, i, _ in obj[key] if m == mid)
            self.assertEqual(static_size(buf, base, offset, index), len(data))
            if not data:
                # No typed request structure to serialize. Check the
                # declared wire size here and the real raw frame in test_roles.
                self.assertIn((mid, index, 0), obj[key])
                self.assertEqual(expected, b"")
                continue
            for reg, val in zip(REGS, [base + offset, direction, mid, src]):
                cpu.reg_write(reg, val)
            cpu.reg_write(UC_ARM_REG_SP, sp)
            cpu.reg_write(UC_ARM_REG_LR, stop | 1)
            cpu.mem_write(sp, struct.pack("<4I", len(data), dst, 512, output))
            cpu.mem_write(src, data)
            cpu.mem_write(output, b"\xff" * 4)
            cpu.emu_start(entry, stop, count=100000)
            self.assertEqual(cpu.reg_read(UC_ARM_REG_PC), stop)
            self.assertEqual(cpu.reg_read(UC_ARM_REG_R0), 0)
            n = int.from_bytes(cpu.mem_read(output, 4), "little")
            self.assertLessEqual(n, 512)
            self.assertEqual(
                bytes(cpu.mem_read(dst, n)), expected, (source.name, sid, mid)
            )
