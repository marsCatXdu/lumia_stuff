"""Can a normal Qualcomm server dispatch produce the observed result codes?

Tests use a 1520 Windows library with synthetic application behavior. The
925 modem is outside the experiment. No guest I/O reaches a real device.
"""

import hashlib
import json
import struct
import unittest

import pefile
from test_arm import REGS, word
from test_catalog import IPC
from test_directory import BASE, CTX, I_PATH, IN, Ipc
from test_events import ON
from test_idl import initialize, scan_bytes
from test_status import error
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_MODE_THUMB,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R10,
    UC_ARM_REG_SP,
)

CSI = ROOT / "inputs/1520gb/qcsium8974.dll"
S4 = ROOT / "inputs/925sg/WMRil.dll"
S800 = ROOT / "inputs/1520gb/WMRil.dll"
XPORT, OPS, ADDRESS, CLIENT, SERVICE, REQUEST = [STOP + i * 0x100 for i in range(1, 7)]
SHIM = 0x50001000


DONORS = {
    0x28: (ROOT / "inputs/Mi4/qcimsRTPSvc8974.dll", 0x27808, 0x884E4),
    0x302: (ROOT / "inputs/Mi4/qcImsDataDaemon8974.dll", 0x5A16, 0x10B20),
}


def register_args(donor, start, thunk):
    # Run the instructions setting up qmi_csi_register in the original image.
    # The donor and QCSI prefer the same base. Stop at the import thunk and
    # translate pointers to the read-only service table in the second VM.
    p = pefile.PE(str(donor))
    image = p.OPTIONAL_HEADER.ImageBase
    cpu = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    cpu.mem_map(image, p.OPTIONAL_HEADER.SizeOfImage)
    cpu.mem_write(image, p.get_memory_mapped_image())
    cpu.mem_map(STOP, 0x10000)
    cpu.reg_write(UC_ARM_REG_R5, ADDRESS)
    cpu.reg_write(UC_ARM_REG_SP, SP)
    (iat,) = [
        s.address
        for dll in p.DIRECTORY_ENTRY_IMPORT
        for s in dll.imports
        if s.name == b"qmi_csi_register"
    ]
    cpu.mem_write(iat, word(STOP | 1))
    cpu.emu_start(image + start + 1, image + thunk, count=48)
    assert cpu.reg_read(UC_ARM_REG_PC) == image + thunk
    cpu.emu_start(image + thunk + 1, STOP, count=4)
    assert cpu.reg_read(UC_ARM_REG_PC) == STOP
    args = [cpu.reg_read(r) - image for r in REGS]
    assert all(0 < r < p.OPTIONAL_HEADER.SizeOfImage for r in args)
    cookie, os_params, out = struct.unpack("<3I", cpu.mem_read(SP, 12))
    assert cookie == out and os_params == ADDRESS
    return args


def simulate(
    radio, sid, msg=None, payload=b"", callback_rc=0, *, loopback=False, handler=None
):
    pins = json.loads((ROOT / "replay/inputs.json").read_text())
    for path in [CSI, radio]:
        expected = pins[path.relative_to(ROOT / "inputs").as_posix()]["sha256"]
        if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            raise ValueError(path.name)
    table, base, _, u, _ = initialize(CSI, radio, b"qmi_idl_message_decode")
    (obj,) = [s for s in scan_bytes(radio.read_bytes()) if int(s["service"], 16) == sid]
    service = base + table.get_rva_from_offset(int(obj["offset"], 16))
    pe = pefile.PE(str(CSI))
    image = pe.OPTIONAL_HEADER.ImageBase
    # Only the DLL's process data section holds mutable service state.
    u.mem_protect(image + 0x7000, 4096, UC_PROT_READ | UC_PROT_WRITE)
    u.mem_map(SHIM, 4096)
    heap = STOP + 0x1000
    traps = {}
    callbacks = []
    replies = []
    controls = []
    io = []
    transactions = []
    phase = (2, 7)
    context = STOP + 0x9000
    sender = word(0) + word(49111)  # Synthetic remote processor and port

    def bind(at, name):
        pc = SHIM + 4 * len(traps)
        traps[pc] = name
        u.mem_write(pc, b"\x70\x47")
        u.mem_write(at, word(pc | 1))

    for dll in pe.DIRECTORY_ENTRY_IMPORT:
        for item in dll.imports:
            if item.name in (
                b"InitializeCriticalSection",
                b"CreateFileW",
                b"GetOverlappedResult",
                b"GetLastError",
                b"ReadFile",
                b"WriteFile",
                b"CreateEventW",
                b"DeviceIoControl",
                b"malloc",
                b"calloc",
                b"free",
                b"memcmp",
                b"sprintf_s",
                b"OutputDebugStringA",
                b"EnterCriticalSection",
                b"LeaveCriticalSection",
            ):
                bind(item.address, item.name.decode())
    bind(OPS + 12, "send")
    bind(SERVICE + 24, "callback")
    u.mem_write(XPORT, struct.pack("<4I", OPS, 8, 1, SERVICE))
    u.mem_write(SERVICE + 12, word(service))
    u.mem_write(SERVICE + 40, word(CLIENT))
    u.mem_write(CLIENT + 20, word(XPORT))
    u.mem_write(CLIENT + 44, word(99))

    def stub(vm, pc, size, unused):
        nonlocal heap
        name = traps[pc]
        a, b, c, d = (vm.reg_read(r) for r in REGS)
        rc = 0
        if name in ("calloc", "malloc"):
            n = a * b if name == "calloc" else a
            rc = heap
            heap += (n + 15) & ~15
            assert heap < STOP + 0x6000
        elif name == "GetOverlappedResult":
            assert loopback and a == 91 and b == context + 0x1C and d == 0
            vm.mem_write(c, word(len(sender + frame)))
            io.append("length")
            rc = 1
        elif name in ("ReadFile", "WriteFile"):
            assert loopback and a == 91
            extra = vm.mem_read(vm.reg_read(UC_ARM_REG_SP), 4)
            if name == "ReadFile":
                assert extra == word(context + 0x44) and c == len(sender + frame)
                vm.mem_write(b, sender + frame)
            else:
                assert extra == word(context + 0x58) and c >= 15
                wire = bytes(vm.mem_read(b, c))
                assert wire[:8] == sender
                assert wire[8:15] == struct.pack("<BHHH", *phase, msg, c - 15)
                replies.append(wire[15:])
            io.append(name)
            vm.mem_write(d, word(c))
            rc = 1
        elif name == "GetLastError":
            assert loopback and io[-1] == "WriteFile"
        elif name == "CreateFileW":
            assert vm.mem_read(a, 16) == (r"\\.\IPC" + "\0").encode("utf-16le")
            rc = 91
        elif name == "CreateEventW":
            rc = 90
        elif name == "DeviceIoControl":
            assert a == 91 and d in (0, 8)
            controls.append((b, bytes(vm.mem_read(c, d)) if d else b""))
            rc = 1  # Capture only. No OS or device handles in the VM.
        elif name == "memcmp":
            rc = int(vm.mem_read(a, c) != vm.mem_read(b, c))
        elif name == "callback":
            assert a == 99 and c == msg
            n = int.from_bytes(vm.mem_read(vm.reg_read(UC_ARM_REG_SP), 4), "little")
            transactions.append(b)
            callbacks.append(bytes(vm.mem_read(d, n)) if n else b"")
            rc = callback_rc
        elif name == "send":
            assert a == 1 and b == ADDRESS
            result = bytes(vm.mem_read(c, d))
            assert result[:7] == struct.pack("<BHHH", 2, 7, msg, d - 7)
            replies.append(result[7:])
        elif name == "sprintf_s":
            vm.mem_write(a, b"\0")
        else:
            assert name in (
                "InitializeCriticalSection",
                "free",
                "OutputDebugStringA",
                "EnterCriticalSection",
                "LeaveCriticalSection",
            )
        vm.reg_write(UC_ARM_REG_R0, rc)

    u.hook_add(UC_HOOK_CODE, stub, begin=SHIM, end=SHIM + 4095)
    if msg is None:
        args = register_args(*DONORS[sid])
        assert base + args[0] == service
        # One stock IPC transport. Model the process setup and OS handles.
        u.mem_write(image + 0x7258, word(1))
        u.mem_write(image + 0x7260, word(image + 0x700C))
        u.mem_write(image + 0x7028, word(STOP + 0x900))
        u.mem_write(SP, struct.pack("<3I", CLIENT, ADDRESS, CLIENT))
        u.mem_write(ADDRESS, word(21) + word(22))
        assert call(u, image + 0x366C, [base + a for a in args]) == 0
        assert int.from_bytes(u.mem_read(CLIENT, 4), "little")
        return controls
    frame = struct.pack("<BHHH", 0, 7, msg, len(payload)) + payload
    if loopback:
        # Model an existing client and a completed data notification. Let
        # the original Windows QCSI read, dispatch and send code run
        # through the mocked OS boundary. No real IPC or driver calls.
        u.mem_write(image + 0x7028, word(STOP + 0x900))
        u.mem_write(OPS + 12, word(image + 0x470D))
        u.mem_write(XPORT + 8, word(context))
        u.mem_write(context, word(XPORT) + word(91))
        u.mem_write(CLIENT + 24, sender)
        u.mem_write(CLIENT + 16, word(51))
        u.mem_write(CLIENT + 60, word(SERVICE))
        u.mem_write(image + 0x72D8, word(CLIENT))
        call(u, image + 0x3E20, [context, 0, 0, 0])
        if handler is not None:
            # Feed the decoded request to the other VM. Replay the ordered
            # send operations after dispatch using this VM's client and
            # transaction IDs, not guest pointers or donor handles.
            assert not callback_rc and len(callbacks) == 1 and not replies
            for op, body in handler(callbacks[0]):
                if op == "qmi_csi_send_resp":
                    addr, key, phase = 0x372C, transactions[0], (2, 7)
                else:
                    assert op == "qmi_csi_send_ind"
                    addr, key, phase = 0x37E0, 51, (4, 0)
                assert 0 < len(body) <= 1024
                u.mem_write(STOP + 0xB000, body)
                assert call(u, image + addr, [key, msg, STOP + 0xB000, len(body)]) == 0
        assert io == ["length", "ReadFile"] + ["WriteFile"] * len(replies)
        return callbacks, replies
    u.mem_write(REQUEST, frame)
    assert call(u, image + 0x2ED0, [XPORT, ADDRESS, REQUEST, len(frame)]) == 0
    return callbacks, replies


@unittest.skipUnless(
    all(p.exists() for p in [CSI, S800, S4]), "Prepare both radio DLLs and 1520 QCSI"
)
class ServerTests(unittest.TestCase):
    def test_application_failure(self):
        for mid, body in [(0x20, b""), (0x21, b""), (0x22, ON)]:
            for code in [0, 1]:
                with self.subTest(message=mid, rc=code):
                    calls, replies = simulate(S800, 33, mid, body, code)
                    self.assertEqual(len(calls), 1)
                    if mid == 0x22:
                        self.assertEqual(calls, [bytes([1, 1, 1, 1, 0, 0, 0, 0])])
                    self.assertEqual(replies, [error(3)] if code else [])

    def test_legacy_descriptor(self):
        calls, replies = simulate(S4, 18, 0x29, b"", 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(replies, [error(3)])
        for mid in [0x1E, 0x37]:
            calls, replies = simulate(S4, 18, mid, b"", 1)
            self.assertEqual(calls, [])
            self.assertEqual(replies, [error(0xFFD5)])


@unittest.skipUnless(
    all(p.exists() for p in [CSI, I_PATH] + [v[0] for v in DONORS.values()]),
    "Prepare the two Mi 4 server DLLs, 1520 QCSI and 925 IPC driver",
)
class DonorDirectoryTests(unittest.TestCase):
    def test_host_service_names(self):
        for sid, (path, _, _) in DONORS.items():
            with self.subTest(service=sid):
                controls = simulate(path, sid)
                self.assertEqual(
                    controls,
                    [(0x12201B, b""), (0x122017, b""), (0x12200C, word(sid) + word(1))],
                )
                # Apply only the name record in an isolated 925 VM. Stop at
                # the driver's local notification boundary, before any IPC.
                code, record = controls[-1]
                ipc = Ipc([])
                ipc.prepare(record, 0)
                ipc.put(BASE + 0x7BE0, 1)  # model local processor ID
                ipc.put(CTX + 4, CTX + 0x100)
                ipc.put(CTX + 0x100, 49111)  # synthetic port
                ipc.run(
                    0x9C9A,
                    0x4072,
                    {
                        UC_ARM_REG_R1: code,
                        UC_ARM_REG_R6: CTX,
                        UC_ARM_REG_R7: IN,
                        UC_ARM_REG_R10: len(record),
                    },
                )
                result, err = ipc.query(IPC, record + word(255) + word(8), 136)
                self.assertEqual(err, 0)
                self.assertEqual(struct.unpack("<6I", result), (1, 1, sid, 1, 1, 49111))
