"""Test the RM-893 Wi-Fi Calling components with synthetic inputs in ARM VMs.

No network, service, subscriber, media or external process is present.
Stop before SIP handle creation, media setup and any call handler.
"""

import hashlib
import json
import unittest

import pefile
from test_arm import REGS, word
from test_callbacks import guest
from test_ril import CLIENT as QCCI
from test_ril import CMD, DRIVER, ERROR, RESULT, SERVICE, VTABLE
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R6,
    UC_ARM_REG_R7,
    UC_ARM_REG_R8,
    UC_ARM_REG_SP,
)

SERVICE_EXE = ROOT / "inputs/925us/IMSService.exe"
RIL = ROOT / "inputs/925us/WMRil.dll"
SIP = ROOT / "inputs/925us/MovialSip.dll"
APP = STOP + 0x1000
CLIENT = APP + 0x100
PRIVATE = APP + 0x200
OBJECT = APP + 0x600
VT = OBJECT + 0x80
OTHER = APP + 0x800
NET = APP + 0x900


def get(u, addr):
    return int.from_bytes(u.mem_read(addr, 4), "little")


def begin(u, base, off):
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + off + 1, STOP, count=20000)


def done(u, value):
    u.reg_write(UC_ARM_REG_R0, value)
    u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))


def gate(power=1, state=5, score=-55, fallback=None):
    # Start at the WLAN recheck immediately before media setup.
    # The artificial threshold and states are test inputs.
    u, base, traps = guest(SIP)
    u.mem_write(APP + 12, word(CLIENT))
    u.mem_write(CLIENT, word(PRIVATE))
    u.mem_write(CLIENT + 12, word(NET))
    u.mem_write(CLIENT + 16, word(score & 0xFFFFFFFF))
    u.mem_write(NET + 0x54, word(fallback if fallback is not None else 1))
    u.mem_write(PRIVATE + 0x110, word(0xFFFFFFBA))
    u.mem_write(PRIVATE + 0x1D4, word(OTHER))
    u.mem_write(OTHER + 0x58, word(0))
    if fallback is None:
        u.mem_write(PRIVATE + 0x27C, word(OBJECT))
    u.mem_write(OBJECT, word(VT))
    settings = {0x14: 1, 0x48: power, 0x24: state}
    for index in settings:
        u.mem_write(VT + index, word(OBJECT + index + 1))
    calls = []
    out = []

    def hook(u, pc, sz, ctx):
        off = pc - base

        # Disable diagnostic output and supply three Wi-Fi interface results.
        if off in (0x7718C, 0xC5B0):
            done(u, int(off == 0xC5B0))
            return
        if pc - OBJECT in settings:
            assert u.reg_read(REGS[0]) == OBJECT
            calls.append(pc - OBJECT)
            u.mem_write(u.reg_read(REGS[1]), word(settings[pc - OBJECT]))
            done(u, 0)
            return
        if off in (0x2B0C6, 0x51000):
            out.append(off == 0x51000)
            u.emu_stop()
        if pc in traps:
            raise RuntimeError(traps[pc])

    u.hook_add(UC_HOOK_CODE, hook)
    u.reg_write(UC_ARM_REG_R6, APP)
    begin(u, base, 0x2AC5C)
    assert len(out) == 1
    return out[0], calls


def header(last):
    # Execute the original setter and both paths in ssc_oper_create.
    # Only the runtime allocation and memory functions are modeled.
    u, base, traps = guest(SIP)
    heap = STOP + 0x9000

    def alloc(n):
        nonlocal heap
        a = heap
        heap += (n + 7) & ~7
        assert heap < STOP + 0x10000
        return a

    def string(p):
        return bytes(u.mem_read(p, 176)).split(b"\0")[0]

    hits = []

    def hook(u, pc, sz, ctx):
        off = pc - base

        if off in (0x6325E, 0x63330):
            sp = u.reg_read(UC_ARM_REG_SP)
            # Header arguments at the two nua_handle call sites.
            hits.append(
                [string(get(u, sp + i)) for i in ([20, 28] if off == 0x63330 else [20])]
            )
            u.emu_stop()
        elif pc in traps:
            a, b, c = [u.reg_read(k) for k in REGS[:3]]
            f = traps[pc]

            if f == "strlen":
                ret = len(string(a))
            elif f in ("memmove", "memcpy"):
                assert c <= 512
                if c:
                    u.mem_write(a, bytes(u.mem_read(b, c)))
                ret = a
            elif f.startswith("??2@Y") or f == "malloc":
                ret = alloc(a)
            elif f.startswith("??3@Y"):
                ret = 0
            else:
                raise ValueError(f, a, b, c)
            done(u, ret)

    u.hook_add(UC_HOOK_CODE, hook)
    values = [b"", b"testwifi", last]
    for i, s in enumerate(values):
        u.mem_write(STOP + 0x2000 + i * 256, s + b"\0")
    # Empty MSVC strings use their inline buffer.
    for v in [0x1A2068, 0x1A2048, 0x1A2030]:
        u.mem_write(base + v, bytes(20) + word(15))
    call(u, base + 0x64858, [STOP + 0x2000, STOP + 0x2100, STOP + 0x2200])
    u.reg_write(UC_ARM_REG_R7, STOP + 0x3000)
    u.reg_write(UC_ARM_REG_R8, STOP + 0x4000)
    u.reg_write(UC_ARM_REG_R6, STOP + 0x5000)
    begin(u, base, 0x631B8)
    assert len(hits) == 1
    return hits[0]


def radio(opened, isim):
    # Run the settings initializer and the separate standard status handler.
    # Open and ISIM lookup outcomes are injected independently.
    u, base, traps = guest(RIL)
    u.mem_map(ERROR, 4096)
    u.mem_write(CMD, word(VTABLE))
    u.mem_write(VTABLE + 0x28, word(ERROR | 1) + word(RESULT | 1))
    u.mem_write(base + 0x20E6E8, word(0))
    for addr in (QCCI, DRIVER, SERVICE + 4):
        u.mem_write(addr, word(10))
    calls = []

    def hook(u, pc, sz, ctx):
        off = pc - base
        a, b, c = [u.reg_read(k) for k in REGS[:3]]
        if off in (0xC89B0, 0xC8118, 0x8C98, 0x8054):
            p = {0xC89B0: DRIVER, 0xC8118: QCCI, 0x8C98: SERVICE, 0x8054: SERVICE}[off]
            u.mem_write(b, word(p))
            done(u, b if off == 0xC8118 else 0)
        elif off == 0xC67E4:
            assert a == QCCI
            calls.append("open")
            done(u, opened)
        elif off == 0xE2070:
            calls.append("lookup")
            u.mem_write(c, word(77))
            done(u, 0 if isim else 0x80004005)
        elif pc == ERROR:
            calls.append(("error", b))
            u.emu_stop()
        elif off == 0x7928:
            sp = u.reg_read(UC_ARM_REG_SP)
            calls.append(("qmi", b, c, get(u, sp), get(u, sp + 8)))
            u.emu_stop()
        elif off == 0x111A38:
            done(u, 0)
        elif pc in traps:
            raise RuntimeError(traps[pc])

    u.hook_add(UC_HOOK_CODE, hook)

    ret = call(u, base + 0xA5980, [SERVICE])
    if not opened:
        return ret, calls
    u.reg_write(REGS[0], CMD)
    begin(u, base, 0x22D14)
    return ret, calls


def route(command):
    u, base, traps = guest(RIL)
    u.mem_write(base + 0x20E6E8, word(0))
    calls = []

    def hook(u, pc, sz, ctx):
        off = pc - base
        if off in (0x27C8, 0x2528):
            done(u, 0)
        elif off in (0xFBCB0, 0xF94C8):
            calls.append(off)
            u.emu_stop()
        elif pc in traps:
            raise AssertionError(traps[pc])

    u.hook_add(UC_HOOK_CODE, hook)

    label = call(u, base + 0xE9E20, [command])
    name = (
        bytes(u.mem_read(label, 60)).decode("utf-16le", errors="replace").split("\0")[0]
    )
    # No number, call body or connection. Stop before the selected handler.
    for r, a in zip(REGS, [APP, command, CLIENT, 0]):
        u.reg_write(r, a)
    begin(u, base, 0xF8F50)
    return name, calls


@unittest.skipUnless(SIP.is_file(), "Prepare the RM-893 Wi-Fi Calling DLL")
class MovialTests(unittest.TestCase):
    @unittest.skipUnless(SERVICE_EXE.is_file(), "Prepare the RM-893 service executable")
    def test_service_links(self):
        files = json.loads((ROOT / "replay/inputs.json").read_text())
        for p in (SERVICE_EXE, SIP):
            expected = files["925us/" + p.name]["sha256"]
            self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(), expected)
        pe = pefile.PE(str(SERVICE_EXE))
        lib = next(
            x for x in pe.DIRECTORY_ENTRY_IMPORT if x.dll.lower() == b"movialsip.dll"
        )
        imports = {x.name for x in lib.imports}
        exports = {x.name for x in pefile.PE(str(SIP)).DIRECTORY_ENTRY_EXPORT.symbols}
        self.assertEqual(len(imports), 12)
        self.assertTrue(imports.issubset(exports))
        for method in [b"?RunSipClient@", b"?IsWiFiEnabled@", b"?StartComponents@"]:
            self.assertTrue(any(name.startswith(method) for name in imports))

    def test_media_gate(self):
        for power, state, score, media in [
            (1, 5, -70, True),
            (1, 5, -71, False),
            (1, 2, -55, False),
            (0, 5, -55, False),
        ]:
            reached, queries = gate(power, state, score)
            self.assertEqual(reached, media)
            self.assertIn(0x48, queries)
            self.assertEqual(0x24 in queries, bool(power))
        # The alternate monitor's numeric states have separate semantics.
        for code in (0, 1, 2, 3, 4, 5):
            self.assertEqual(gate(fallback=code), (code in (0, 3), []))

    def test_network_headers(self):
        current = b"P-Access-Network-Info: IEEE-802.11; i-wlan-node-id=testwifi\r\n"
        self.assertEqual(header(b""), [current])
        for last in (b"3GPP-E-UTRAN-FDD", b"3GPP-E-UTRAN-TDD", b"3GPP-GERAN"):
            self.assertEqual(
                header(last),
                [current, b"P-Last-Access-Network-Info: " + last + b"\r\n"],
            )


@unittest.skipUnless(RIL.is_file(), "Prepare the RM-893 T-Mobile radio library")
class TMobileRadioTests(unittest.TestCase):
    def test_initializer_and_status(self):
        self.assertEqual(radio(0, False), (0, ["open"]))
        self.assertEqual(
            radio(1, False), (1, ["open", "lookup", ("error", 0x80004005)])
        )
        self.assertEqual(
            radio(1, True), (1, ["open", "lookup", ("qmi", 2, 0x48, 0, 20)])
        )

    def test_ims_phone_dispatch(self):
        self.assertEqual(route(0x31), ("RIL_COMMAND_DIAL", [0xFBCB0]))
        self.assertEqual(route(0x52), ("RIL_COMMAND_GETIMSSTATUS", [0xF94C8]))
