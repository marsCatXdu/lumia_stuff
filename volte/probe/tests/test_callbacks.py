"""Isolated ARM callback and Windows candidate-selection tests.

The VMs exchange synthetic values only. No guest I/O reaches the host.
"""

import hashlib
import json
import struct
import unittest

import pefile
from test_arm import REGS, tlv, word
from test_idl import initialize
from test_server import (
    ADDRESS,
    CSI,
    DONORS,
    REQUEST,
    SERVICE,
    SHIM,
    register_args,
    simulate,
)
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_THUMB, Uc
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R6,
    UC_ARM_REG_SP,
)

DCM, RTP = 770, 40
OEM = ROOT / "inputs/925sg/CmOemUtil.dll"
NET = ROOT / "inputs/925sg/CmNet.dll"


def guest(path):
    # Pin all tested code, even when this test runs in isolation.
    data = path.read_bytes()
    pin = json.loads((ROOT / "replay/inputs.json").read_text())[
        path.relative_to(ROOT / "inputs").as_posix()
    ]
    assert hashlib.sha256(data).hexdigest() == pin["sha256"]
    image = pefile.PE(data=data)
    base = image.OPTIONAL_HEADER.ImageBase
    vm = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    vm.mem_map(base, image.OPTIONAL_HEADER.SizeOfImage)
    vm.mem_write(base, image.get_memory_mapped_image())
    vm.mem_map(STOP, 0x10000)
    vm.mem_map(SHIM, 4096)
    traps = {}
    for lib in image.DIRECTORY_ENTRY_IMPORT:
        for sym in lib.imports:
            address = SHIM + 4 * len(traps)
            traps[address] = sym.name.decode() if sym.name else lib.dll
            vm.mem_write(address, b"\x70\x47")
            vm.mem_write(sym.address, word(address | 1))
    return vm, base, traps


def experiment(sid, ready=True, media_result=1, profile=6, ipv=0):
    # Message 0x20 is PDP activation for DCM and initialization for RTP.
    # Call the real QCSI decoder first, then marshal only the decoded body.

    path, *_ = DONORS[sid]
    value = (
        b"\x03ims" + struct.pack("<4I", 0, 1, ipv, profile)
        if sid == DCM
        else word(profile)
    )
    (body,), replies = simulate(path, sid, 0x20, tlv(1, value))
    assert not replies
    return run_callback(sid, body, ready, media_result)


def run_callback(sid, body, ready=True, media_result=1):
    path = DONORS[sid][0]
    _, connect, _, callback = register_args(*DONORS[sid])
    assert len(body) == (136 if sid == DCM else 4)
    vm, base, traps = guest(path)
    heap = STOP + 0x9000
    events = []
    # Replace logging, and only the RTP engine boundary, with VM stubs.
    local = (
        {0x19B0: "log", 0x1740: "log", 0xDA80: "log", 0xD918: "log"}
        if sid == DCM
        else {0x2E1B8: "log", 0x9ED8: "media"}
    )
    for key, name in local.items():
        vm.mem_write(base + key, b"\x70\x47")
        traps[base + key] = name

    def get(p):
        return int.from_bytes(vm.mem_read(p, 4), "little")

    def stub(u, pc, sz, unused):
        nonlocal heap
        if pc not in traps:
            if sid == DCM and pc - base == 0xA564:
                a = u.reg_read(UC_ARM_REG_R0)
                events.append(
                    (
                        "pdn",
                        get(a),
                        bytes(vm.mem_read(a + 4, 4)),
                        get(a + 104),
                        get(a + 108),
                        get(a + 212),
                    )
                )
            return
        name = traps[pc]
        a, b, c, d = (u.reg_read(r) for r in REGS)
        if name == "log":
            return
        result = 0
        if name == "strlen":
            result = bytes(vm.mem_read(a, 128)).index(0)
        elif name == "_vswprintf_c_l":
            fmt = bytes(vm.mem_read(c, 24)).decode("utf-16le").split("\0")[0]
            src = get(get(vm.reg_read(UC_ARM_REG_SP)))
            apn = bytes(vm.mem_read(src, 40)).split(b"\0")[0].decode()
            dest = fmt.replace("%hs", apn)
            result = len(dest)
            assert (
                fmt in ("IMS-%hs-v4", "IMS-%hs-v6") and apn == "ims" and len(dest) < b
            )
            vm.mem_write(a, (dest + "\0").encode("utf-16le"))
        elif name == "ActivateCellularConnection":
            # Return FALSE for every call, including retries. Never load Windows code here.
            events.append(
                (name, bytes(vm.mem_read(a, 24)).decode("utf-16le").split("\0")[0])
            )
        elif name == "NotifyUnicastIpAddressChange":
            vm.mem_write(get(vm.reg_read(UC_ARM_REG_SP)), word(85))
        elif name == "sendto":
            events.append(("local_event", c))
            result = c
        elif name == "Sleep":
            pass
        elif name == "malloc":
            result = heap
            heap += (a + 7) & ~7
            assert heap < STOP + 0xA000
        elif name == "memset":
            vm.mem_write(a, bytes([b]) * c)
            result = a
        elif name == "_strdup":
            assert bytes(vm.mem_read(a, 4)) == b"ims\0"
            result = heap
            vm.mem_write(heap, b"ims\0")
            heap += 8
        elif name == "strncpy_s":
            assert bytes(vm.mem_read(c, 4)) == b"ims\0" and b >= 4 and d >= 3
            vm.mem_write(a, b"ims\0")
        elif name == "free":
            pass
        elif name in ["qmi_csi_send_resp", "qmi_csi_send_ind"]:
            events.append((name, a, b, bytes(vm.mem_read(c, d))))
        elif name == "media":
            assert get(a) == base + 0x28389
            events.append((name, media_result))
            result = media_result
        else:
            raise ValueError(name, hex(u.reg_read(UC_ARM_REG_LR)), a, b, c, d)
        vm.reg_write(UC_ARM_REG_R0, result)

    vm.hook_add(UC_HOOK_CODE, stub)
    vm.mem_write(REQUEST, body)
    if sid == DCM:
        # Inert tracing state. The donor initializes DatadCapability in its
        # startup sequence before calling network setup at 0x8C3E.
        vm.mem_write(base + 0x2000C, word(STOP + 0xB000))
        assert get(base + 0x20B08) == 0
        if ready:
            vm.reg_write(UC_ARM_REG_SP, SP)
            vm.emu_start(base + 0x8BAF, base + 0x8C26, count=64)
            assert vm.reg_read(UC_ARM_REG_PC) == base + 0x8C26
            assert get(base + 0x20B08) == 1
    elif ready:
        # Execute the donor's post-registration assignment, prior to connect.
        vm.reg_write(UC_ARM_REG_R6, SERVICE)
        vm.emu_start(base + 0x2788D, base + 0x278A0, count=10)
        assert (
            vm.reg_read(UC_ARM_REG_PC) == base + 0x278A0
            and get(base + 0xE4C38) == base + 0x27429
        )
    assert call(vm, base + connect, [51, SERVICE, ADDRESS]) == 0
    conn = get(ADDRESS)
    assert conn
    vm.mem_write(SP, word(len(body)) + word(SERVICE))
    assert call(vm, base + callback, [conn, 71, 32, REQUEST]) == 0
    return events


def to_wire(sid, idx, body):
    path = DONORS[sid][0]
    _, base, entry, cpu, _ = initialize(CSI, path, b"qmi_idl_message_encode")
    offset = base + register_args(*DONORS[sid])[0]
    src, dst, n = STOP + 0x8800, STOP + 0xC000, STOP + 0x8200
    cpu.mem_write(SP, struct.pack("<4I", len(body), dst, 512, n))
    cpu.mem_write(src, body)
    assert call(cpu, entry, [offset, idx, 32, src]) == 0
    size = int.from_bytes(cpu.mem_read(n, 4), "little")
    assert 0 < size <= 512
    return bytes(cpu.mem_read(dst, size))


def candidate_prefix(name, found):
    # Run the stock 925 helper through candidate selection. For a positive
    # candidate stop on entry to the separate acquisition stub.
    u, base, traps = guest(OEM)
    u.mem_write(REQUEST, (name + "\0").encode("utf-16le"))
    rows = []

    def stub(vm, pc, size, data):
        sym = traps[pc]
        a, b, c, d = (vm.reg_read(r) for r in REGS)
        if sym == "memset":
            assert b == 0 and c == 996
            vm.mem_write(a, bytes(c))
            result = a
        elif sym == "??3@YAXPAX@Z":  # operator delete on the unused details buffer
            assert a == 0
            result = 0
        elif sym in ("EnterCriticalSection", "LeaveCriticalSection"):
            result = 0
        else:
            rows.append(sym)
            result = 0
            if sym == "CmApiInit":
                result = 1
            elif sym == "CmCreateSession":
                result = 91
            elif sym == "CmSetRequirements":
                assert a == 91 and c == 20
                assert struct.unpack("<5I", vm.mem_read(b, c)) == (4, 1, 3, 2, 1)
            elif sym == "CmGetFirstCandidateConnection":
                assert (a, b, c) == (91, REQUEST, 0)
                vm.mem_write(d, word(84 if found else 0))
                result = 0 if found else 13012
            elif sym == "CmAcquireConnection":
                assert found and a == 84
                vm.emu_stop()
            elif sym == "CmCloseSession":
                assert a == 91
            else:
                assert sym == "CmApiDeinit", sym
        vm.reg_write(UC_ARM_REG_R0, result)

    u.hook_add(UC_HOOK_CODE, stub, begin=SHIM, end=SHIM + 4095)
    for reg, val in zip(REGS, [REQUEST, ADDRESS, SERVICE, SERVICE + 16]):
        u.reg_write(reg, val)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + 0x124D, STOP, count=10000)
    pc = u.reg_read(UC_ARM_REG_PC)
    if found:
        assert traps.get(pc) == "CmAcquireConnection"
    else:
        assert pc == STOP and u.reg_read(UC_ARM_REG_R0) == 0
    return rows


@unittest.skipUnless(
    all(x.is_file() for x in [CSI, DONORS[DCM][0], DONORS[RTP][0]]),
    "Prepare both Mi 4 servers and 1520 QCSI",
)
class CallbackTests(unittest.TestCase):
    def verify(self, sid, events, indication):
        self.assertEqual(events[0][:3], ("qmi_csi_send_resp", 71, 32))
        self.assertEqual(to_wire(sid, 1, events[0][3]), tlv(2, bytes(4)))
        self.assertEqual(events[-1][:3], ("qmi_csi_send_ind", 51, 32))
        self.assertEqual(to_wire(sid, 2, events[-1][3]), indication)

    def test_io_loop(self):
        # Repeat a synthetic DCM/RTP request on the real read/write path.
        # Force the application to decline it. Check address, transaction,
        # message and payload throughout, including the reply at WriteFile.
        for sid, body in [
            (DCM, b"\x03ims" + struct.pack("<4I", 0, 1, 0, 6)),
            (RTP, word(6)),
        ]:
            path = DONORS[sid][0]
            with self.subTest(service=sid):
                params = (path, sid, 0x20, tlv(1, body), 1)
                direct, _ = simulate(*params)
                self.assertEqual(len(direct), 1)
                self.assertEqual(
                    simulate(*params, loopback=True),
                    (direct, [tlv(2, struct.pack("<HH", 1, 3))]),
                )

    def test_io_with_application(self):
        # The DLLs share a preferred base address. Bridge the two VMs
        # using only the decoded body and the resulting typed messages.
        for sid, value, indication in [
            (
                DCM,
                b"\x03ims" + struct.pack("<4I", 0, 1, 0, 6),
                tlv(2, struct.pack("<HH", 0, 13)) + tlv(1, b"\1"),
            ),
            (RTP, word(6), tlv(1, word(1))),
        ]:
            with self.subTest(service=sid):

                def handler(body, sid=sid):
                    events = run_callback(sid, body)
                    return [
                        (op, blob)
                        for op, _, mid, blob in (events[0], events[-1])
                        if mid == 32
                    ]

                calls, replies = simulate(
                    DONORS[sid][0],
                    sid,
                    0x20,
                    tlv(1, value),
                    loopback=True,
                    handler=handler,
                )
                self.assertEqual(len(calls), 1)
                self.assertEqual(replies, [tlv(2, bytes(4)), indication])

    def test_data(self):
        status = tlv(2, struct.pack("<HH", 0, 13)) + tlv(1, b"\1")
        off = experiment(DCM, False)
        self.assertEqual(len(off), 2)
        self.verify(DCM, off, status)
        for ipv, ver in enumerate((4, 6)):
            trace = experiment(DCM, ipv=ipv)
            self.assertEqual(
                trace[1:-1],
                [("pdn", 1, b"ims\0", ipv + 1, 10, 6)]
                + [("ActivateCellularConnection", f"IMS-ims-v{ver}")] * 4
                + [("local_event", 12)],
            )
            self.verify(DCM, trace, status)

    def test_media(self):
        trace = experiment(RTP)
        self.assertEqual(trace[1:-1], [("media", 1)])
        self.verify(RTP, trace, tlv(1, word(1)))
        self.assertEqual(experiment(RTP, media_result=0), [trace[0], ("media", 0)])
        # No post-registration dispatcher means the client gets no message here.
        self.assertEqual(experiment(RTP, False), [("media", 1)])


@unittest.skipUnless(
    OEM.is_file() and NET.is_file(), "Prepare RM-892 CmOemUtil and CmNet"
)
class ManagerTests(unittest.TestCase):
    def test_candidate_before_acquisition(self):
        pin = json.loads((ROOT / "replay/inputs.json").read_text())["925sg/CmNet.dll"]
        self.assertEqual(hashlib.sha256(NET.read_bytes()).hexdigest(), pin["sha256"])
        exports = {
            s.name: s.address
            for s in pefile.PE(str(NET)).DIRECTORY_ENTRY_EXPORT.symbols
        }
        prefix = [
            "CmApiInit",
            "CmCreateSession",
            "CmSetRequirements",
            "CmGetFirstCandidateConnection",
        ]
        cleanup = ["CmCloseSession", "CmApiDeinit"]
        self.assertEqual(
            [exports[n.encode()] for n in prefix + cleanup],
            [0x518D, 0x5225, 0x52ED, 0x579D, 0x528D, 0x51D5],
        )
        for name in ["IMS-ims-v4", "IMS-ims-v6"]:
            self.assertEqual(candidate_prefix(name, False), prefix + cleanup)
            self.assertEqual(
                candidate_prefix(name, True), prefix + ["CmAcquireConnection"]
            )
