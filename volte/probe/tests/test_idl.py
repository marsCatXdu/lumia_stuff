"""Check the new voice selector and two reply layouts against the RM-892 IDL."""

import hashlib
import struct
import sys
import unittest
from pathlib import Path

from test_arm import REGS, SELECTOR, response
from test_stock import DLL, HASH, ROOT
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

sys.path.insert(0, str(ROOT))
from replay.replay import initialize, scan_bytes, static_size

RADIO = Path(DLL).with_name("WMRil.dll")
RADIO_HASH = "ba6558c9cdba041964c5b0ea5644d47da88e3145e753d0cb8685b34f8616c0dd"


@unittest.skipUnless(
    DLL.is_file() and RADIO.is_file(), "Prepare the two 925 DLLs first"
)
class StockLayouts(unittest.TestCase):
    def test_voice_selector_and_preference_replies(self):
        self.assertEqual(hashlib.sha256(DLL.read_bytes()).hexdigest(), HASH)
        self.assertEqual(hashlib.sha256(RADIO.read_bytes()).hexdigest(), RADIO_HASH)
        services = {int(s["service"], 16): s for s in scan_bytes(RADIO.read_bytes())}
        table, base, entry, cpu, buf = initialize(DLL, RADIO, b"qmi_idl_message_encode")
        stop, sp, output, src, dst = (
            0x60000000,
            0x60008000,
            0x60008200,
            0x60008800,
            0x60009000,
        )

        # Synthetic C structures. Field offsets depend on this exact WMRil build.
        cases = [
            (9, 0, 0x41, bytes(16) + b"\1\1", SELECTOR),
            (9, 1, 0x41, bytes(68) + struct.pack("<II", 1, 3), response(9, 0x41)),
            (3, 1, 0x73, struct.pack("<QQQQ", 0, 1, 8, 3), response(3, 0x73)),
        ]
        for sid, direction, mid, data, expected in cases:
            obj = services[sid]
            offset = table.get_rva_from_offset(int(obj["offset"], 16))
            key = ("reqs", "resps")[direction]
            index = next(i for m, i, _ in obj[key] if m == mid)
            self.assertEqual(static_size(buf, base, offset, index), len(data))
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
            self.assertEqual(
                int.from_bytes(cpu.mem_read(output, 4), "little"), len(expected)
            )
            self.assertEqual(bytes(cpu.mem_read(dst, len(expected))), expected)
