"""Run stock WP proxy and radio commands up to a local error or QMI submission.
All frames are synthetic. No actual radio, Windows service or I/O is present.
"""

import struct
import unittest

from test_arm import REGS, tlv, word
from test_callbacks import SHIM, guest
from test_ril import S4 as CLIENT_925
from test_ril import S800 as CLIENT_1520
from test_ril import Radio
from test_server import S4, S800
from test_stock import ROOT
from test_wms import SP, STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R9,
    UC_ARM_REG_SP,
)

PROXY = ROOT / "inputs/925sg/rilProxy.dll"
CELL = ROOT / "inputs/925sg/CellularAPI.dll"


def dm(f, item, write=False, flag=1, response=None):
    u, base, traps = guest(f)
    is4 = f == S4
    cmd, vt, inputp = [STOP + i * 0x1000 for i in range(1, 4)]
    error = SHIM + 0xE00
    u.mem_write(base + (0x1DD640 if is4 else 0x268298), word(0))
    u.mem_write(cmd, word(vt))
    u.mem_write(vt + 0x28, word(error | 1) + word(error + 5))
    buf = word(0) + word(item)
    if write:
        buf += word(528) + word(1) + word(flag) + bytes(516)
    u.mem_write(inputp, buf)
    result = []

    def hook(vm, pc, size, ctx):
        off = pc - base
        a, b, c, d = [u.reg_read(r) for r in REGS]
        if pc == error:
            result.append(("err", b))
            u.emu_stop()
            return
        if off == (0x7178 if is4 else 0x9A7C):
            qlen, dst, n = struct.unpack(
                "<3I", u.mem_read(u.reg_read(UC_ARM_REG_SP), 12)
            )
            assert qlen < 2048
            data = bytes(u.mem_read(d, qlen)) if qlen else b""
            if response is not None:
                expected = (8, 0x26, 0, 280) if is4 else (8, 0x37, 1, 36)
                assert (b, c, qlen, n) == expected and len(response) == n
                u.mem_write(dst, response)
                u.reg_write(UC_ARM_REG_R0, 0)
                u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
                return
            result.append(("request", b, c, qlen, n, data))
            u.emu_stop()
            return
        if is4 and response is not None and off in (0xEE424, 0xEDA44):
            # Stock RM-892 result object constructor and buffer allocator.
            if off == 0xEDA44:
                assert a == 528
            u.reg_write(UC_ARM_REG_R0, a if off == 0xEE424 else STOP + 0x5000)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            return
        if off == (0x1CFB0 if is4 else 0x125E14) and response is not None:
            # Capture the typed result just before stock buffer construction.
            assert c == 528
            result.append(bytes(u.mem_read(b, c)))
            u.emu_stop()
            return
        if off == (0xED8FC if is4 else 0x12C3BC) and response is not None:
            assert a == 20
            u.reg_write(UC_ARM_REG_R0, STOP + 0x4000)
            u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))
            return
        if pc not in traps:
            return
        sym = traps[pc]
        if sym == "memset":
            u.mem_write(a, bytes([b]) * c)
            v = a
        elif sym in ("memcpy", "memmove"):
            u.mem_write(a, bytes(u.mem_read(b, c)))
            v = a
        elif sym == "strncmp":
            left = bytes(u.mem_read(a, c)).split(b"\0", 1)[0]
            right = bytes(u.mem_read(b, c)).split(b"\0", 1)[0]
            v = ((left > right) - (left < right)) & 0xFFFFFFFF
        else:
            raise AssertionError(sym)
        u.reg_write(UC_ARM_REG_R0, v)

    u.hook_add(UC_HOOK_CODE, hook)
    start, execute = (
        (0x51D90, 0x51310)
        if is4 and write
        else (0x1D56C, 0x1C768)
        if is4
        else (0x65918, 0x64730)
        if write
        else (0x24478, 0x22BBC)
    )
    rc = call(u, base + start, [cmd, inputp, len(buf), 0])
    assert rc == 0, hex(rc)
    assert u.mem_read(cmd + (0x34 if is4 else 0x48), len(buf)) == buf
    u.reg_write(UC_ARM_REG_R0, cmd)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + execute + 1, STOP, count=20000)
    assert len(result) == 1, result
    return result[0]


def frame(entry, item=25, flag=1):
    vm, base, traps = guest(PROXY)
    output = []

    def hook(u, pc, size, ctx):
        if pc == base + 0x2304:
            ptr = u.reg_read(UC_ARM_REG_R9)
            n = struct.unpack("<I", u.mem_read(u.reg_read(UC_ARM_REG_SP) + 0x68, 4))[0]
            assert n <= 548
            output.append(bytes(u.mem_read(ptr, n)))
            u.emu_stop()
        if pc in traps:
            assert traps[pc] == "memcpy_s", traps[pc]
            a, b, c, d = [u.reg_read(r) for r in REGS]
            assert b == d == 528
            u.mem_write(a, bytes(u.mem_read(c, d)))
            u.reg_write(UC_ARM_REG_R0, 0)

    vm.hook_add(UC_HOOK_CODE, hook)
    vm.mem_write(SP, word(STOP + 0x1000))
    vm.mem_write(STOP + 0x1000, word(528) + word(1) + word(flag) + bytes(516))
    for reg, val in zip(REGS, [STOP + 0x3000, 0x9876, 0, item]):
        vm.reg_write(reg, val)
    vm.reg_write(UC_ARM_REG_SP, SP)
    vm.reg_write(UC_ARM_REG_LR, STOP | 1)
    vm.emu_start((base + entry) | 1, STOP, count=500)
    assert len(output) == 1
    return output[0]


@unittest.skipUnless(PROXY.is_file(), "Prepare the pinned 925 rilProxy")
class ProxyCommands(unittest.TestCase):
    def test_result_callback(self):
        # Run initialization through storage of the callback arguments,
        # then dispatch a synthetic error for one pending GET context.
        proxy_callback()

    def test_envelopes(self):
        for entry, cmd, body in [
            (0x3A10, 8, b""),
            (0x4464, 0x52, word(0)),
            (0x39A4, 0x5C, word(0) + word(25)),
            (
                0x39C8,
                0x5D,
                word(0) + word(25) + word(528) + word(1) + word(1) + bytes(516),
            ),
        ]:
            self.assertEqual(frame(entry), word(3) + word(cmd) + word(0x9876) + body)


@unittest.skipUnless(
    S4.is_file() and S800.is_file(), "Prepare both pinned WMRil images"
)
class RadioCommands(unittest.TestCase):
    def test_stock_names(self):
        for f, entry, arg, name in [
            (S4, 0xE8C60, 0x81000005, "RIL_E_OPNOTSUPPORTED"),
            (S800, 0x1307F4, 25, "RILDMCONFIG_IMS_VOICE_ENABLED"),
        ]:
            vm, base, _ = guest(f)
            ptr = call(vm, base + entry, [arg])
            expected = (name + "\0").encode("utf-16le")
            self.assertEqual(vm.mem_read(ptr, len(expected)), expected)

    def test_925_gets(self):
        for item, msg, n in [(1, 0x25, 64), (4, 0x27, 284), (7, 0x26, 280)]:
            self.assertEqual(dm(S4, item), ("request", 8, msg, 0, n, b""))
        self.assertEqual(dm(S4, 8), ("err", 0x81000005))

    @unittest.skipUnless(CLIENT_925.is_file(), "Prepare RM-892 QCCI")
    def test_925_test_mode(self):
        radio = Radio(CLIENT_925)
        for flag in (0, 1, None):
            raw = tlv(2, bytes(4))
            if flag is not None:
                raw += tlv(0x13, bytes([flag]))
            decoded = radio.decode(18, 1, 0x26, raw, 280)
            expected = (
                ("err", 0x81000001)
                if flag is None
                else word(528) + word(1) + word(flag) + bytes(516)
            )
            self.assertEqual(dm(S4, 7, response=decoded), expected)

    @unittest.skipUnless(CLIENT_1520.is_file(), "Prepare RM-937 QCCI")
    def test_1520_switch(self):
        # Vary only the voice bit, keeping the adjacent field opposite.
        radio = Radio(CLIENT_1520)
        for flag in (0, 1):
            raw = (
                tlv(2, bytes(4))
                + tlv(0x12, bytes([1 - flag]))
                + tlv(0x13, bytes([flag]))
            )
            decoded = radio.decode(18, 1, 0x37, raw, 36)
            self.assertEqual(
                dm(S800, 25, response=decoded),
                word(528) + word(1) + word(flag) + bytes(516),
            )

    def test_voice(self):
        self.assertEqual(dm(S4, 25), ("err", 0x81000005))
        self.assertEqual(dm(S800, 25), ("request", 8, 0x37, 1, 36, b"\0"))
        for flag in (0, 1):
            self.assertEqual(dm(S4, 25, True, flag), ("err", 0x81000005))
            self.assertEqual(
                dm(S800, 25, True, flag),
                ("request", 8, 0x36, 20, 16, bytes(4) + bytes([1, flag]) + bytes(14)),
            )


def cellular(write, flag=1):
    u, base, traps = guest(CELL)
    obj, cb, vt, value, queue, radio, out, mem = [STOP + i * 0x500 for i in range(1, 9)]

    def get(p):
        return struct.unpack("<I", u.mem_read(p, 4))[0]

    u.mem_write(obj, word(base + 0x1820))
    u.mem_write(obj + 8, word(base + 0x1800) + word(queue))
    u.mem_write(obj + 0x40, word(radio))
    u.mem_write(radio + 0x38, word(1) + word(0x9876))
    u.mem_write(cb, word(vt))
    u.mem_write(vt + 4, word(SHIM + 0xE01))
    u.mem_write(SHIM + 0xE00, b"\x70\x47")
    u.mem_write(value, word(528) + word(1) + word(flag) + bytes(516))
    u.mem_write(SP, word(25))
    expected = get(base + (0x773CC if write else 0x773D0)) & ~1
    args = []

    def hook(vm, pc, size, ctx):
        a, b, c, d = [vm.reg_read(r) for r in REGS]
        off = pc - base
        if pc == expected:
            assert (
                a == 0x9876
                and get(b + 4) == cb
                and get(b + 8) == 25
                and c == 0
                and d == 25
            )
            if write:
                args.append(bytes(vm.mem_read(get(vm.reg_read(UC_ARM_REG_SP)), 528)))
            else:
                args.append(b"")
            vm.emu_stop()
            return
        if off == 0x2A860:
            assert a in (12, 528)
            vm.reg_write(UC_ARM_REG_R0, out if a == 12 else mem)
            vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))
        if pc in traps:
            sym = traps[pc]
            if sym == "memset":
                vm.mem_write(a, bytes([b]) * c)
            elif sym == "memcpy":
                vm.mem_write(a, bytes(vm.mem_read(b, c)))
            elif sym in (
                "EnterCriticalSection",
                "LeaveCriticalSection",
                "GetCurrentThreadId",
            ):
                vm.reg_write(UC_ARM_REG_R0, 1)
            else:
                raise AssertionError(sym)

    u.hook_add(UC_HOOK_CODE, hook)
    for reg, v in zip(REGS, [obj, cb, 25, value if write else 25]):
        u.reg_write(reg, v)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(get(get(obj) + (0x4C if write else 0x48)), STOP, count=5000)
    assert len(args) == 1
    return args[0]


@unittest.skipUnless(
    CELL.is_file() and PROXY.is_file(), "Prepare RM-892 CellularAPI and rilProxy"
)
class CellularCommands(unittest.TestCase):
    def test_voice_routing(self):
        # Begin at the cellular vtable used by CspIms, with an idle queue
        # and synthetic initialized radio. Stop at the imported proxy call.
        self.assertEqual(frame(0x39A4)[12:], word(0) + word(25) + cellular(False))
        for flag in (0, 1):
            self.assertEqual(
                frame(0x39C8, flag=flag)[12:], word(0) + word(25) + cellular(True, flag)
            )


def proxy_callback():
    u, base, traps = guest(PROXY)
    obj, buf, head, node, ctx, token = [STOP + 0x1000 * i for i in range(1, 7)]
    callback = SHIM + 0xE00

    def get(p):
        return struct.unpack("<I", u.mem_read(p, 4))[0]

    def hook(vm, pc, size, ctx):
        if pc == base + 0x1A0A or pc == callback:
            vm.emu_stop()
        elif pc == base + 0x310C:  # local context removal
            vm.reg_write(UC_ARM_REG_PC, vm.reg_read(UC_ARM_REG_LR))
        elif pc in traps:
            sym = traps[pc]
            if sym == "??2@YAPAXI@Z":
                assert vm.reg_read(UC_ARM_REG_R0) == 0xD8
                vm.reg_write(UC_ARM_REG_R0, obj)
            elif sym != "LeaveCriticalSection":
                raise AssertionError(sym)

    u.hook_add(UC_HOOK_CODE, hook)
    u.mem_write(SP, word(0) + word(token) + word(STOP + 0x7000) + word(STOP + 0x7100))
    for r, v in zip(REGS, [1, callback | 1, callback + 5, 0]):
        u.reg_write(r, v)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + 0x3F89, STOP, count=5000)
    assert u.reg_read(UC_ARM_REG_PC) == base + 0x1A0A
    assert bytes(u.mem_read(obj + 0x30, 16)) == word(1) + word(callback | 1) + word(
        callback + 5
    ) + word(token)
    u.mem_write(obj + 0xCC, word(buf))
    u.mem_write(obj + 0xB4, word(head))
    u.mem_write(head, word(node) * 3)
    u.mem_write(head + 0x15, b"\1")
    u.mem_write(node, word(head) * 3 + word(ctx))
    u.mem_write(
        buf,
        word(4)
        + word(2)
        + word(0x5C)
        + word(ctx)
        + word(16)
        + word(0)
        + word(0x81000005)
        + word(0),
    )
    u.reg_write(UC_ARM_REG_R0, obj)
    u.reg_write(REGS[1], 32)
    u.reg_write(UC_ARM_REG_SP, SP)
    u.reg_write(UC_ARM_REG_LR, STOP | 1)
    u.emu_start(base + 0x27F1, STOP, count=5000)
    assert u.reg_read(UC_ARM_REG_PC) == callback
    assert [u.reg_read(r) for r in REGS] == [obj, 2, ctx, buf + 16]
    sp = u.reg_read(UC_ARM_REG_SP)
    assert get(sp) == 16 and get(sp + 4) == token
