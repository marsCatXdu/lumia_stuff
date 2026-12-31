"""Compare the RM-892 and RM-937 radio libraries at the Windows result boundary.

Only synthetic inputs. No Windows API, QMI transport, subscriber or modem.
Each result is captured before control could return to a Windows consumer.
"""

import hashlib
import json
import struct
import unittest

import pefile
from test_arm import REGS, tlv, word
from test_idl import initialize, scan_bytes
from test_status import OK, error
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_MODE_THUMB,
    UC_PROT_EXEC,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

INPUTS = ROOT / "inputs"
S4 = INPUTS / "925sg/qccium8960.dll"
S800 = INPUTS / "1520gb/qccium8974.dll"
CMD, VTABLE = STOP + 0x100, STOP + 0x500
SERVICE, DRIVER, CLIENT, APP = (
    STOP + 0x1000,
    STOP + 0x1400,
    STOP + 0x1800,
    STOP + 0x1C00,
)
BLOB, OUTPUT = STOP + 0x2000, STOP + 0x3000
ERROR, RESULT = 0x50000000, 0x50000004
SMS, VOICE = 1, 2
HANDLE = 77  # synthetic ISIM app handle


class Radio:
    def __init__(self, client):
        self.s4 = client == S4
        radio = client.with_name("WMRil.dll")
        pinned = json.loads((ROOT / "replay/inputs.json").read_text())
        for path in [client, radio]:
            digest = pinned[path.relative_to(INPUTS).as_posix()]["sha256"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
                raise ValueError(path.name)
        # The decoder and radio DLL each run at their preferred image base.
        table, base, self.decode_entry, self.codec, _ = initialize(
            client, radio, b"qmi_idl_message_decode"
        )
        self.objects = {
            int(s["service"], 16): base
            + table.get_rva_from_offset(int(s["offset"], 16))
            for s in scan_bytes(radio.read_bytes())
        }
        pe = pefile.PE(str(radio), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.size = pe.OPTIONAL_HEADER.SizeOfImage
        self.image = pe.get_memory_mapped_image()

    def decode(self, sid, direction, mid, data, n):
        src, dst = STOP + 0x1000, STOP + 0x2000
        cpu = self.codec
        cpu.mem_write(src, data)
        cpu.mem_write(dst, bytes(n))
        cpu.mem_write(SP, struct.pack("<III", len(data), dst, n))
        assert (
            call(cpu, self.decode_entry, [self.objects[sid], direction, mid, src]) == 0
        )
        return bytes(cpu.mem_read(dst, n))

    def encode_settings(self, sid, mid, data):
        _, _, entry, u, _ = initialize(
            S800, S800.with_name("WMRil.dll"), b"qmi_idl_message_encode"
        )
        src, dst, out = STOP + 0x1000, STOP + 0x2000, STOP + 0x3000
        u.mem_write(src, data)
        u.mem_write(SP, struct.pack("<4I", len(data), dst, 512, out))
        assert call(u, entry, [self.objects[sid], 0, mid, src]) == 0
        n = int.from_bytes(u.mem_read(out, 4), "little")
        assert n <= 512
        return bytes(u.mem_read(dst, n))

    def reset(self, reply):
        self.calls = []
        self.result = None
        self.reply = reply
        u = self.cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(self.base, self.size, UC_PROT_READ | UC_PROT_EXEC)
        u.mem_write(self.base, self.image)
        u.mem_map(STOP, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
        u.mem_map(ERROR, 4096, UC_PROT_READ | UC_PROT_EXEC)
        u.mem_write(CMD, word(VTABLE))
        u.mem_write(VTABLE + 0x28, word(ERROR | 1) + word(RESULT | 1))
        for p in (CLIENT, DRIVER, SERVICE + 4, APP + 4):
            u.mem_write(p, word(10))  # Retain test-owned objects.
        if self.s4:
            trace = 0x1DD640
            hooks = (
                0xC8028,
                0xC7790,
                0xC5E6C,
                0x84E8,
                0x227F4,
                0x7178,
                0xED8FC,
                0xEE424,
                0xEDA44,
                0xC7668,
                0xD3978,
                0x70A6C,
            )
        else:
            trace = 0x268298
            hooks = (
                0x1030E8,
                0x10206C,
                0xA82D4,
                0x101468,
                0x1005D8,
                0xD7CA0,
                0x12C3BC,
                0x125E14,
                0x1373AC,
                0x137394,
                0xA71C,
                0xA860,
                0x9A7C,
            )
        u.mem_write(self.base + trace, bytes(4))
        for pc in [self.base + x for x in hooks] + [ERROR, RESULT]:
            u.hook_add(UC_HOOK_CODE, self.intercept, begin=pc, end=pc)

    def read(self, addr):
        return int.from_bytes(self.cpu.mem_read(addr, 4), "little")

    def capture(self, reference):
        addr = self.read(self.read(reference) + 8)
        size = self.read(addr)
        assert size == (24 if self.s4 else 540)
        # First six DWORDs share the RILIMSSTATUS_V1 layout. V3 adds a
        # serving domain and system type. No domain string is retained.
        header = struct.unpack("<6I", self.cpu.mem_read(addr, 24))
        self.result = (*header, self.read(addr + 536) if size == 540 else None)
        self.cpu.emu_stop()

    def intercept(self, u, pc, size, unused):
        a, b, c, d = [u.reg_read(r) for r in REGS]
        off = pc - self.base
        if pc == ERROR:
            self.result = b
            u.emu_stop()
            return
        if pc == RESULT:
            self.capture(b)
            return
        if off == 0x70A6C:
            assert b == 0x10000124  # RIL_NOTIFY_IMSSTATUS
            self.capture(c)
            return

        ret = 0
        if off in (0xC8028, 0x1030E8):
            u.mem_write(b, word(DRIVER))
        elif off in (0xC7790, 0x10206C):
            u.mem_write(b, word(CLIENT))
            ret = b
        elif off in (0xC5E6C, 0xA82D4):
            assert a == CLIENT
            self.calls.append("open")
            ret = 1  # Model successful QMI client initialization, no transport.
        elif off == 0x101468:
            self.calls.append(("subscribe", b, c))
        elif off == 0x1005D8:
            assert a == CLIENT and (b, d) in [(0x2A, 32), (0x22, 8)]
            self.calls.append(("send", b, bytes(u.mem_read(c, d))))
            dst, n = struct.unpack("<2I", u.mem_read(u.reg_read(UC_ARM_REG_SP), 8))
            assert n == 8
            u.mem_write(dst, bytes(n))
        elif off in (0x84E8, 0xC7668, 0xA71C, 0xA860):
            u.mem_write(b, word(APP if off == 0xA860 else SERVICE))
        elif off in (0x227F4, 0xD3978, 0xD7CA0):
            u.mem_write(b, word(HANDLE))
            ret = int(off == 0xD3978)
        elif off in (0xED8FC, 0x12C3BC):
            assert a == 20
            ret = BLOB
        elif off == 0xEE424:
            ret = a
        elif off == 0xEDA44:
            assert a == 24
            ret = OUTPUT
        elif off == 0x125E14:
            assert a == BLOB and c == 540
            u.mem_write(OUTPUT, bytes(u.mem_read(b, c)))
            u.mem_write(BLOB, struct.pack("<5I", 1, 0, OUTPUT, 0, c))
            ret = BLOB
        elif off == 0x137394:
            assert c <= 540 and SP - 1024 <= a <= SP - c
            u.mem_write(a, bytes([b]) * c)
            ret = a
        elif off in (0x7178, 0x9A7C):
            qlen, dst, n = struct.unpack(
                "<3I", u.mem_read(u.reg_read(UC_ARM_REG_SP), 12)
            )
            # WMRil internal selectors differ from QMI service IDs.
            sid = {2: 5, 8: 18, 9: 33}[b]
            assert qlen == (0 if self.s4 else 1)
            assert SP - 1024 <= dst <= SP - n and n <= 284
            self.calls.append((sid, c, n))
            # Assume successful settings reads with no optional fields.
            wire = OK if sid == 18 else self.reply
            u.mem_write(dst, self.decode(sid, 1, c, wire, n))
        else:
            assert off == 0x1373AC  # trace label comparison
        u.reg_write(UC_ARM_REG_R0, ret)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def status(self, reply, notify=False):
        self.reset(reply)
        u = self.cpu
        # Start the original IMS settings initialization function. Stub its
        # client open and dependencies, not its control flow or message choice.
        assert call(u, self.base + (0xA4FF0 if self.s4 else 0xD7460), [SERVICE]) == 1
        if not self.s4:
            assert call(u, self.base + 0xD6300, [APP]) == 1
        self.startup = self.calls
        self.calls = []
        entry = 0x225BC if self.s4 else 0x2AC74
        if notify:
            assert self.s4
            entry = 0xCC274  # SMSServiceClass::ProcessTransportLayerInfoInd
            data = self.decode(5, 2, 0x49, reply, 12)
            u.mem_write(CMD + 0x100, word(CMD + 0x200))
            u.mem_write(
                CMD + 0x200, struct.pack("<5I", 3, 0, CMD + 0x300, 0, len(data))
            )
            u.mem_write(CMD + 0x300, data)
            u.reg_write(REGS[1], CMD + 0x100)
            u.reg_write(REGS[2], 0)
        u.reg_write(UC_ARM_REG_R0, CMD)
        u.reg_write(UC_ARM_REG_SP, SP)
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        u.emu_start(self.base + entry + 1, STOP, count=100000)
        assert self.result is not None
        return self.result


@unittest.skipUnless(
    S4.is_file() and S4.with_name("WMRil.dll").is_file(), "Prepare RM-892 inputs"
)
class Status925(unittest.TestCase):
    def test_queries_and_notifications(self):
        radio = Radio(S4)
        self.assertEqual(radio.status(error(52)), 0x81000047)
        self.assertEqual(radio.calls, [(5, 0x48, 20)])
        for registered, capability, mask, fmt in [
            (1, 1, SMS, 1),
            (1, 0, SMS, 2),
            (0, 1, 0, 0),
        ]:
            for notify in (False, True):
                with self.subTest(
                    registered=registered, capability=capability, notify=notify
                ):
                    reg = bytes([registered])
                    info = bytes([0, capability])
                    if notify:
                        wire = tlv(1, reg) + tlv(0x10, info)
                    else:
                        wire = OK + tlv(0x10, reg) + tlv(0x11, info)
                    params = 15 if registered else (1 if notify else 3)
                    handle = 0 if params == 1 else HANDLE
                    self.assertEqual(
                        radio.status(wire, notify),
                        (24, params, 0, handle, mask, fmt, None),
                    )
                    self.assertEqual(radio.startup, ["open"])
                    self.assertEqual(radio.calls, [] if notify else [(5, 0x48, 20)])


@unittest.skipUnless(
    S800.is_file() and S800.with_name("WMRil.dll").is_file(), "Prepare RM-937 inputs"
)
class Status1520(unittest.TestCase):
    def test_voice_and_sms(self):
        radio = Radio(S800)
        sms = tlv(0x10, word(2))
        voice = tlv(0x11, word(2)) + tlv(0x14, word(1))
        service = (33, 0x21, 88)
        self.assertEqual(radio.status(error(3)), 0x81000001)
        self.assertEqual(radio.calls, [service])
        self.assertEqual(
            radio.startup,
            [
                "open",
                ("subscribe", 8, 0x2E),
                ("send", 0x2A, bytes(6) + b"\1\1" + bytes(24)),
                "open",
                ("subscribe", 9, 0x24),
                ("subscribe", 9, 0x25),
                ("send", 0x22, b"\0\0\1\1\1\1\0\0"),
            ],
        )
        self.assertEqual(
            radio.encode_settings(18, 0x2A, radio.startup[2][2]), tlv(0x13, b"\1")
        )
        self.assertEqual(
            radio.encode_settings(33, 0x22, radio.startup[6][2]),
            tlv(0x11, b"\1") + tlv(0x12, b"\1"),
        )
        for fields, mask, system in [
            (voice, VOICE, 2),
            (sms, SMS, 0),
            (voice + sms, SMS | VOICE, 2),
            (tlv(0x11, word(0)), 0, 0),
            (tlv(0x11, word(1)), 0, 0),
        ]:
            with self.subTest(fields=fields):
                params = 7 | (32 if system else 0)
                self.assertEqual(
                    radio.status(OK + fields), (540, params, 0, HANDLE, mask, 0, system)
                )
                expected = [service, (18, 0x28, 276)]
                if mask & SMS:
                    expected.append((18, 0x27, 284))
                self.assertEqual(radio.calls, expected)
