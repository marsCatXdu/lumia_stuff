"""Connect the SG carrier templates to the RM-892 driver's GET path in memory."""

import csv
import hashlib
import json
import re
import unittest
import uuid
import xml.etree.ElementTree as ET
from collections import Counter

from test_arm import REGS, word
from test_callbacks import NET, guest
from test_idl import MBB
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_SP

CAB = ROOT / "inputs/1520sg/ProvisionDataCriticalSettings.cab"
MBB8974 = ROOT / "inputs/1520sg/qcmbb8974.sys"
INTERNET = uuid.UUID("9476c91d-608f-47b6-856a-1d90c1bed333")
IMS = uuid.UUID("6f614da0-beaf-493b-bfbf-445c782aaea0")
UT = uuid.UUID("a4d83d5c-0090-4e85-9999-4ec0bff23117")


def lookup(guid):
    # Use the GET branch of the factory handler, from a synthetic idle
    # state. Capture the typed request just before it would be queued.
    u, base, traps = guest(MBB)
    adapter = 0x70000000
    u.mem_map(adapter, 0x10000)
    state, req, out, txn, body = [STOP + n * 0x400 for n in range(1, 6)]
    u.mem_write(base + 0x42170, word(STOP + 0x2000))
    u.mem_write(req + 0x1C, guid.bytes_le)
    u.mem_write(SP + 20, word(out))
    u.mem_write(txn + 0x2C, word(body))
    for reg, arg in zip(REGS, [adapter, state, req, 0]):
        u.reg_write(reg, arg)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.reg_write(UC_ARM_REG_SP, SP)
    events = []

    def get(addr):
        return int.from_bytes(u.mem_read(addr, 4), "little")

    def trace(vm, pc, size, data):
        off = pc - base
        if off == 0x3534:
            status = vm.reg_read(UC_ARM_REG_R0)
            events.append(("lookup", status))
            if status:
                vm.emu_stop()
            else:
                record = vm.reg_read(UC_ARM_REG_SP) + 0x50
                assert vm.mem_read(record, 16) == guid.bytes_le
        elif off == 0x1644:  # Format a diagnostic for the negative control.
            vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))
        elif off == 0x765C:
            # Provide an inert transaction and its zero-filled request buffer.
            assert [vm.reg_read(r) for r in REGS] == [adapter, 0, 0x2B, 0]
            vm.reg_write(UC_ARM_REG_R0, txn)
            vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))
        elif off == 0x7448:
            assert [vm.reg_read(r) for r in REGS[:2]] == [adapter, txn]
            assert get(txn + 0x4C) == 1 and get(txn + 0x2C) == body
            events.append(("request", get(txn + 0x28), get(body), get(body + 4)))
            vm.emu_stop()
        elif pc in traps:
            raise AssertionError(traps[pc])

    u.hook_add(UC_HOOK_CODE, trace)
    u.emu_start(base + 0x32E5, STOP, count=10000)
    assert u.reg_read(UC_ARM_REG_PC) - base in (0x3534, 0x7448)
    return events


ALT_IDS = {
    uuid.UUID(g)
    for g in (
        "eb1826e8-5d5a-4be5-be34-943ec6679dee",
        "bd382a7a-8777-47c5-969c-39023db382e8",
    )
}


class MappingTests(unittest.TestCase):
    @unittest.skipUnless(MBB.is_file(), "Prepare RM-892 broadband driver")
    def test_all_p2_ids(self):
        # The 3GPP read path may be many-to-one. Exercise each of the
        # 28 rows rather than assigning ownership from one example GUID.
        vm, base, _ = guest(MBB)
        call(vm, base + 0x31098, [0] * 4)
        ids = {
            uuid.UUID(bytes_le=bytes(vm.mem_read(base + 0x44BE8 + i * 40, 16)))
            for i in range(28)
        }
        self.assertEqual(len(ids), 28)
        p2 = set()
        for guid in ids:
            events = lookup(guid)
            self.assertEqual(events[0], ("lookup", 0))
            self.assertEqual(events[1][:3], ("request", 0x2B, 0))
            if events[1][3] == 2:
                p2.add(guid)
        self.assertEqual(p2, ALT_IDS | {IMS})

    @unittest.skipUnless(MBB.is_file(), "Prepare RM-892 broadband driver")
    def test_profile_indices(self):
        for id_, index in [(INTERNET, 1), (IMS, 2), (UT, 3)]:
            with self.subTest(index=index):
                self.assertEqual(
                    lookup(id_), [("lookup", 0), ("request", 0x2B, 0, index)]
                )
        self.assertEqual(lookup(uuid.UUID(int=0)), [("lookup", 0xC0000001)])

    @unittest.skipUnless(MBB8974.is_file(), "Prepare RM-937 SG broadband driver")
    def test_1520_table(self):
        vm, base, _ = guest(MBB8974)
        call(vm, base + 0x1AF7C, [0] * 4)
        self.assertEqual(vm.mem_read(base + 0x65844, 4), word(1))
        for offset, guid, index in [
            (0x140, INTERNET, 1),
            (0x460, IMS, 2),
            (0x488, UT, 3),
        ]:
            self.assertEqual(
                vm.mem_read(base + 0x65848 + offset, 40),
                guid.bytes_le + word(1) + word(index) + bytes(16),
            )

    @unittest.skipUnless(CAB.is_file(), "Prepare the RM-937 SG carrier CAB")
    def test_sg_entries(self):
        try:
            import libarchive
        except (ImportError, OSError):
            self.skipTest(
                "Install libarchive and libarchive-c from requirements-survey.txt"
            )
        raw = CAB.read_bytes()
        pin = json.loads((ROOT / "replay/inputs.json").read_text())[
            CAB.relative_to(ROOT / "inputs").as_posix()
        ]
        self.assertEqual(hashlib.sha256(raw).hexdigest(), pin["sha256"])
        with (ROOT / "results/singapore.csv").open() as source:
            entries = {
                r["entry"]: r["network"]
                for r in csv.DictReader(source)
                if r["sample"] == "1520sg"
            }
        self.assertEqual(sorted(entries.values()), ["525-01", "525-03", "525-05"])
        hints = {"data": set(), "mms": set(), "ut": set()}
        all_voice = Counter()
        templates = 0
        alt_count = 0
        with libarchive.memory_reader(raw) as archive:
            for item in archive:
                if not re.fullmatch(
                    r"Uicc_Connectivity_Connections_[0-9]+\.provxml", item.pathname
                ):
                    continue
                doc = ET.fromstring(b"".join(item.get_blocks()))
                cells = doc.find("./characteristic[@type='CM_CellularEntries']")
                if cells is None:
                    continue
                templates += 1
                for cell in cells.findall("./characteristic"):
                    values = {
                        p.get("name"): p.get("value")
                        for p in cell.iter("parm")
                        if p.get("name")
                        in ("OemConnectionId", "GPRSInfoAccessPointName")
                    }
                    guid = values.get("OemConnectionId")
                    if not guid:
                        continue
                    if uuid.UUID(guid) in ALT_IDS:
                        alt_count += 1
                    if uuid.UUID(guid) == IMS:
                        self.assertTrue(
                            cell.get("type", "").endswith("_v$(__MVID)@WAP")
                        )
                        all_voice[
                            values.get("GPRSInfoAccessPointName", "").lower()
                        ] += 1
                if item.pathname not in entries:
                    continue
                network = entries.pop(item.pathname)
                with self.subTest(network=network):
                    ids = {}
                    for conn in cells.findall("./characteristic"):
                        name = conn.get("type", "")
                        fields = {
                            p.get("name"): p.get("value")
                            for p in conn.iter("parm")
                            if p.get("name")
                            in {
                                "AlwaysOn",
                                "GPRSInfoAccessPointName",
                                "OemConnectionId",
                                "IPType",
                                "Enabled",
                            }
                        }
                        apn = fields.get("GPRSInfoAccessPointName", "")
                        if "_m$(__MVID)" in name and apn:
                            hints["mms"].add(apn.lower())
                        if apn == "ims":
                            role = "ims"
                        elif apn.lower() in ("stm-ut", "xcap", "shxcap"):
                            role = "ut"
                        elif fields.get("AlwaysOn") == "1":
                            role = "data"
                        else:
                            continue
                        if role in hints:
                            hints[role].add(apn.lower())
                        self.assertNotIn(role, ids)
                        ids[role] = uuid.UUID(fields["OemConnectionId"])
                        if role == "ims":
                            self.assertEqual(fields["GPRSInfoAccessPointName"], "ims")
                            self.assertEqual(fields["AlwaysOn"], "0")
                            self.assertEqual(fields["Enabled"], "1")
                            self.assertEqual(fields["IPType"], "IPv4v6")
                            self.assertNotIn(name, ("IMS-ims-v4", "IMS-ims-v6"))
                    self.assertEqual(ids, {"data": INTERNET, "ims": IMS, "ut": UT})
        self.assertEqual(templates, 1244)
        self.assertEqual(alt_count, 0)
        self.assertEqual(
            all_voice,
            {"ims": 44, "none": 2, "mcnims": 6, "ims-olp": 1, "ntnvolte-srn": 2},
        )
        self.assertFalse(entries)
        self.assertEqual(hints["data"], {"e-ideas", "shwap", "sunsurf"})
        self.assertEqual(hints["mms"], {"e-ideas", "miworld", "shmms"})
        self.assertEqual(hints["ut"], {"stm-ut", "xcap", "shxcap"})

    @unittest.skipUnless(NET.is_file(), "Prepare RM-892 CmNet.dll")
    def test_result_code(self):
        # Link the event template's numeric result map to the same DLL's
        # RT_MESSAGETABLE entries. No installed message catalog required.
        u, base, _ = guest(NET)
        entry = 0x100C0 + 4 + 7 * 12
        start, end, offset = [
            int.from_bytes(u.mem_read(base + entry + i, 4), "little") for i in (0, 4, 8)
        ]
        self.assertEqual((start, end), (0xD0000001, 0xD0000026))
        messages = {}
        for key in range(start, end + 1):
            addr = base + 0x100C0 + offset
            size = int.from_bytes(u.mem_read(addr, 2), "little")
            self.assertTrue(4 < size <= 256)
            self.assertEqual(u.mem_read(addr + 2, 2), b"\1\0")
            messages[key] = (
                bytes(u.mem_read(addr + 4, size - 4))
                .decode("utf-16le")
                .rstrip("\r\n\0")
            )
            offset += size
        mapping = {}
        for i in range(len(messages)):
            addr = base + 0x11290 + 8 * i
            key = int.from_bytes(u.mem_read(addr, 4), "little")
            val = int.from_bytes(u.mem_read(addr + 4, 4), "little")
            mapping[key] = messages[val]
        self.assertEqual(mapping[13003], "CMRE_INVALID_CONNECTION")
        self.assertEqual(mapping[13012], "CMRE_NO_CONNECTIONS")
        self.assertEqual(mapping[13029], "CMRE_ACCESS_DENIED")
        self.assertNotEqual(mapping[13003], "CMRE_CONNECTION_DOES_NOT_EXIST")
