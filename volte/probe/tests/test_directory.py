"""Run 0.7 reads through the original RM-892 directory handlers in Unicorn.

The two drivers run in independent VMs. Only synthetic CTL version records
and synthetic IPC registrations exist. We model the kernel framework calls,
not boot, access control, driver loading, or modem operation.
"""

import hashlib
import json
import struct
import unittest

import pefile
from test_arm import tlv, word
from test_catalog import IPC, LOOKUPS, QMUX, SERVERS, VERSIONS, Catalogue
from test_stock import ROOT
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R10,
    UC_ARM_REG_SP,
)

Q_PATH = ROOT / "inputs/925sg/qcqmux8960.sys"
I_PATH = ROOT / "inputs/925sg/qcipcrouter8960.sys"
BASE = 0x400000
DATA, IN, OUT, CTX = 0x60000000, 0x60002000, 0x60003000, 0x60004000
SP, STOP, SHIM = DATA + 0xE000, BASE + 0x1000, 0x50000000


class Driver:
    def __init__(self, path):
        data = path.read_bytes()
        item = path.relative_to(ROOT / "inputs").as_posix()
        expected = json.loads((ROOT / "replay/inputs.json").read_text())[item]["sha256"]
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(item)
        pe = pefile.PE(data=data, fast_load=True)
        assert pe.OPTIONAL_HEADER.ImageBase == BASE
        self.u = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
        u.mem_map(BASE, pe.OPTIONAL_HEADER.SizeOfImage)
        u.mem_write(BASE, pe.get_memory_mapped_image())
        u.mem_map(DATA, 0x10000)
        u.mem_map(SHIM, 0x1000)
        self.heap = DATA + 0x8000
        self.stubs = {}
        u.hook_add(UC_HOOK_CODE, self.stub, begin=SHIM, end=SHIM + 0xFFF)

    def put(self, address, value):
        self.u.mem_write(address, word(value))

    def install(self, offset, name):
        pc = SHIM + len(self.stubs) * 4
        self.stubs[pc] = name
        self.put(BASE + offset, pc | 1)
        self.u.mem_write(pc, b"\x70\x47")

    def stub(self, u, pc, size, unused):
        name = self.stubs[pc]
        r3 = u.reg_read(UC_ARM_REG_R3)
        rc = 0
        if name in ("input", "output"):
            input_buffer = name == "input"
            self.put(r3, IN if input_buffer else OUT)
            length_address = int.from_bytes(
                u.mem_read(u.reg_read(UC_ARM_REG_SP), 4), "little"
            )
            self.put(length_address, self.input_size if input_buffer else self.capacity)
        elif name == "context":
            rc = CTX
        elif name == "complete":
            self.completed = (u.reg_read(UC_ARM_REG_R2), r3)
        elif name == "allocate":
            n = u.reg_read(UC_ARM_REG_R1)
            assert 0 < n <= 128
            rc = self.heap
            self.heap += (n + 15) & ~15
            assert self.heap < SP - 0x1000
        else:
            assert name in ("lock", "unlock", "free")
        u.reg_write(UC_ARM_REG_R0, rc)

    def run(self, begin, end, regs):
        self.u.reg_write(UC_ARM_REG_SP, SP)
        self.u.reg_write(UC_ARM_REG_LR, STOP | 1)
        for r, v in regs.items():
            self.u.reg_write(r, v)
        self.u.emu_start(BASE + begin + 1, BASE + end, count=100000)
        assert self.u.reg_read(UC_ARM_REG_PC) == BASE + end
        return self.u.reg_read(UC_ARM_REG_R0)

    def prepare(self, request, capacity):
        self.completed = None
        self.u.mem_write(SP, bytes(256))
        self.u.mem_write(IN, request)
        self.u.mem_write(OUT, b"\xa5" * capacity)
        self.u.mem_write(CTX, bytes(256))
        self.input_size, self.capacity = len(request), capacity


class Qmux(Driver):
    def __init__(self, versions):
        super().__init__(Q_PATH)
        for offset, name in [
            (0x434, "input"),
            (0x438, "output"),
            (0x328, "context"),
            (0x4E4, "lock"),
            (0x4E8, "unlock"),
            (0x424, "complete"),
        ]:
            self.install(0xA9E0 + offset, name)
        self.put(BASE + 0xA13C, DATA + 0x100)  # tracing off
        # CTL 21 service list TLV. Exercise the actual unaligned decoder
        # and its cache-fill loop, excluding boot-time device notifications.
        entries = b"".join(
            struct.pack("<BHH", sid, *pair) for sid, pair in versions.items()
        )
        record = tlv(1, bytes([len(versions)]) + entries)
        self.u.mem_write(IN, record)
        assert (
            self.run(
                0x291C,
                0x1000,
                {UC_ARM_REG_R0: IN, UC_ARM_REG_R1: len(record), UC_ARM_REG_R3: OUT},
            )
            == 0
        )
        self.run(0x6602, 0x6654, {UC_ARM_REG_R6: OUT})

    def query(self, code, request, capacity):
        self.prepare(request, capacity)
        self.put(SP + 0xC0, code)
        self.run(
            0x18516,
            0x18CF2,
            {
                UC_ARM_REG_R6: BASE + 0xB0B0,
                UC_ARM_REG_R7: BASE + 0xA9E0,
                UC_ARM_REG_R10: CTX,
            },
        )
        assert self.completed == (0, 4)
        return bytes(self.u.mem_read(OUT, 4)), 0


class Ipc(Driver):
    def __init__(self, servers):
        super().__init__(I_PATH)
        for offset, name in [
            (0x6030, "lock"),
            (0x6054, "unlock"),
            (0x605C, "free"),
            (0x6064, "allocate"),
            (0x71C0 + 0x424, "complete"),
        ]:
            self.install(offset, name)
        # Seed the local directory. The driver itself searches for the ID
        # and applies its version mask, constructs records and reports size.
        previous = 0
        for n, entry in enumerate(servers):
            p = DATA + 0x5000 + n * 32
            self.u.mem_write(p, struct.pack("<6I", *entry, 0, previous))
            previous = p
        self.put(BASE + 0x7B60, previous)

    def query(self, code, request, capacity):
        self.prepare(request, capacity)
        self.put(SP + 0x18, capacity)
        self.run(
            0x9C9A,
            0x9FEC,
            {
                UC_ARM_REG_R1: code,
                UC_ARM_REG_R5: OUT,
                UC_ARM_REG_R7: IN,
                UC_ARM_REG_R10: len(request),
            },
        )
        status, n = self.completed
        if status == 0xC0000225:
            return b"", 1168
        assert status == 0 and 8 <= n <= capacity
        return bytes(self.u.mem_read(OUT, n)), 0


@unittest.skipUnless(
    Q_PATH.is_file() and I_PATH.is_file(), "Prepare both 925 directory drivers"
)
class DirectoryTests(unittest.TestCase):
    def test_app_against_drivers(self):
        vms = {QMUX: Qmux(VERSIONS), IPC: Ipc(SERVERS)}

        class Integrated(Catalogue):
            def lookup(self, code, request, capacity):
                return vms[code].query(code, request, capacity)

        phone = Integrated()
        log = phone.execute()
        reference = Catalogue()
        self.assertEqual(log, reference.execute())
        self.assertEqual(phone.msg, reference.msg)
        self.assertEqual(phone.calls, LOOKUPS)
        self.assertEqual(phone.exit, 0)

    def test_rm892_screen(self):
        # Synthetic CTL records and ports reproduce only the displayed fields.
        versions = {
            18: (1, 0),
            33: (1, 0),
            9: (2, 1),
            3: (1, 25),
            5: (1, 10),
            1: (1, 23),
            2: (1, 13),
        }
        drivers = {
            QMUX: Qmux(versions),
            IPC: Ipc([(18, 1, 0, 45678), (33, 1, 0, 45679)]),
        }

        class Baseline(Catalogue):
            def lookup(self, code, request, capacity):
                return drivers[code].query(code, request, capacity)

        phone = Baseline()
        phone.execute()
        self.assertEqual(phone.calls, LOOKUPS)
        self.assertEqual(
            phone.msg.splitlines(),
            [
                "QMUX / IPC    Exit 0",
                "IMS   1.0   N0",
                "IMSA   1.0   N0",
                "RTP   0.0   -",
                "DCM   n/a   -",
                "DSD   0.0   -",
                "PDC   0.0   -",
                "VOICE   2.1   -",
                "NAS   1.25   -",
                "WMS   1.10   -",
                "WDS   1.23   -",
                "DMS   1.13   -",
            ],
        )

    def test_shared_cache(self):
        driver = Qmux({18: (1, 261), 33: (1, 7)})
        for link in range(6):
            for sid, minor in [(18, 261), (33, 7)]:
                reply, _ = driver.query(QMUX, word(sid) + word(link), 4)
                self.assertEqual(struct.unpack("<HH", reply), (1, minor))

    def test_directory_node_and_instance(self):
        driver = Ipc(
            [(33, 0x301, 3, 50001), (33, 0x702, 9, 50002), (33, 0x101, 4, 50003)]
        )
        data, err = driver.query(IPC, struct.pack("<4I", 33, 1, 255, 8), 136)
        self.assertEqual(err, 0)
        self.assertEqual(
            struct.unpack("<10I", data),
            (2, 2, 33, 0x301, 3, 50001, 33, 0x101, 4, 50003),
        )
