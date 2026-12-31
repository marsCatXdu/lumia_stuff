"""Run the RM-892 WMS status path with synthetic decoded messages only."""

import hashlib
import struct
import unittest

import pefile
from test_arm import REGS, tlv
from test_idl import DLL, HASH, RADIO, RADIO_HASH, initialize, scan_bytes
from test_status import error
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

STOP = 0x60000000
SP = STOP + 0x8000


def call(cpu, entry, args):
    for reg, val in zip(REGS, args):
        cpu.reg_write(reg, val)
    cpu.reg_write(UC_ARM_REG_SP, SP)
    cpu.reg_write(UC_ARM_REG_LR, STOP | 1)
    cpu.emu_start(entry | 1, STOP, count=100000)
    assert cpu.reg_read(UC_ARM_REG_PC) == STOP
    return cpu.reg_read(UC_ARM_REG_R0)


@unittest.skipUnless(DLL.is_file() and RADIO.is_file(), "Prepare RM-892 inputs first")
class StockWms(unittest.TestCase):
    def test_get_wms_ims_status(self):
        self.assertEqual(hashlib.sha256(DLL.read_bytes()).hexdigest(), HASH)
        data = RADIO.read_bytes()
        self.assertEqual(hashlib.sha256(data).hexdigest(), RADIO_HASH)
        (svc,) = (s for s in scan_bytes(data) if s["service"] == "0x5")
        self.assertEqual(svc["major"], 1)
        self.assertIn((0x48, 0), [(m, l) for m, _, l in svc["reqs"]])
        table, base, decode, codec, _ = initialize(
            DLL, RADIO, b"qmi_idl_message_decode"
        )
        obj = base + table.get_rva_from_offset(int(svc["offset"], 16))

        # Separate address spaces. WMRil and the client share a preferred base.
        pe = pefile.PE(data=data, fast_load=True)
        image = pe.OPTIONAL_HEADER.ImageBase
        cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        cpu.mem_map(image, pe.OPTIONAL_HEADER.SizeOfImage, UC_PROT_READ | UC_PROT_EXEC)
        cpu.mem_write(image, pe.get_memory_mapped_image())
        cpu.mem_map(STOP, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
        cpu.mem_write(image + 0x1DD640, bytes(4))  # No trace sink in the VM.
        # GetWMSIMSStatus calls the common synchronous request helper.
        # Its internal selector 2 goes to GetSMSService. It is distinct from
        # raw QMI service ID 5. Stop at this boundary before any actual I/O.
        frames = []

        def request(emu, pc, sz, unused):
            _, service, msg, request_ptr = [emu.reg_read(r) for r in REGS]
            request_size, dst, size = struct.unpack(
                "<3I", emu.mem_read(emu.reg_read(UC_ARM_REG_SP), 12)
            )
            frames.append((service, msg, request_ptr, request_size, size))
            assert SP - 512 <= dst <= SP - 20 and size == 20
            emu.mem_write(dst, bytes(codec.mem_read(STOP + 0x3000, size)))
            emu.reg_write(UC_ARM_REG_R0, 0)
            emu.reg_write(UC_ARM_REG_PC, emu.reg_read(UC_ARM_REG_LR))

        helper = image + 0x7178
        cpu.hook_add(UC_HOOK_CODE, request, begin=helper, end=helper)

        # status byte, RIL SMS format. Absent transport and absent
        # registration take different branches in this build.
        ok = tlv(2, bytes(4))
        registered = tlv(0x10, b"\1")
        gw = tlv(0x11, b"\0\1")
        cases = [
            (registered + gw, (0, 1, 1)),
            (registered + tlv(0x11, b"\0\0"), (0, 1, 2)),
            (tlv(0x10, b"\0") + gw, (0, 0, 0)),
            (gw, (0, 0, 0)),
            (registered, (0x81000001, 0, 0)),
            (b"", (0x81000001, 0, 0)),
        ]
        replies = [(ok + fields, expected) for fields, expected in cases]
        # The WMS helper leaves both output variables untouched on error.
        # Check both the reported device error and a network error control.
        for code, qmi_name, rc, ril_name in [
            (52, "QMI_ERR_DEVICE_NOT_READY_V01", 0x81000047, "RIL_E_NOTREADY"),
            (53, "QMI_ERR_NETWORK_NOT_READY_V01", 0x81000013, "RIL_E_NONETWORKSVC"),
        ]:
            for rva, arg, name in [(0xE8728, code, qmi_name), (0xE8C60, rc, ril_name)]:
                ptr = call(cpu, image + rva, [arg])
                expected = (name + chr(0)).encode("utf-16le")
                self.assertEqual(bytes(cpu.mem_read(ptr, len(expected))), expected)
            replies.append((error(code), (rc, 0xFF, 0xFFFFFFFF)))
        for blob, expected in replies:
            with self.subTest(blob=blob):
                src, dst = STOP + 0x2000, STOP + 0x3000
                codec.mem_write(src, blob)
                codec.mem_write(dst, bytes(20))
                codec.mem_write(SP, struct.pack("<III", len(blob), dst, 20))
                self.assertEqual(call(codec, decode, [obj, 1, 0x48, src]), 0)
                out = STOP + 0x4000
                cpu.mem_write(out, b"\xff" * 8)
                rc = call(cpu, image + 0x22928, [STOP + 0x1000, out, out + 4])
                self.assertEqual(frames.pop(), (2, 0x48, 0, 0, 20))
                self.assertFalse(frames)
                self.assertEqual(
                    (rc, *struct.unpack("<B3xI", cpu.mem_read(out, 8))), expected
                )
