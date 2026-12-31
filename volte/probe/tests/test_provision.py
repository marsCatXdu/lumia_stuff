"""Run RM-892 IMS provisioning in isolation with simulated registry and cellular calls.
The phone app contains no provisioning or registry write operations.
"""

import unittest

from test_arm import REGS, word
from test_callbacks import guest
from test_server import SHIM
from test_stock import ROOT
from test_wms import STOP, call
from unicorn import UC_HOOK_CODE
from unicorn.arm_const import UC_ARM_REG_R0, UC_ARM_REG_SP

CSP = ROOT / "inputs/925sg/CspIms.dll"


def wide(s):
    return (s + "\0").encode("utf-16le")


def regaction(operation, rc=0):
    u, base, traps = guest(CSP)
    args = STOP + 0x1000
    obj = STOP + 0x1100
    api = STOP + 0x1200
    table = STOP + 0x1300
    key = STOP + 0x1400
    trap = SHIM + 0xF80
    u.mem_write(args + 20, word(key))
    u.mem_write(key, wide("IMSServices/Operations/" + operation))
    u.mem_write(base + 0x720C, word(obj))
    u.mem_write(obj + 0x3C, word(api))
    u.mem_write(api, word(table))
    u.mem_write(table + 0x4C, word(trap | 1))
    u.mem_write(trap, b"\x70\x47")
    traps[trap] = "cellular"
    events = []

    def get(p):
        return int.from_bytes(u.mem_read(p, 4), "little")

    def text(p):
        return (
            bytes(u.mem_read(p, 240))
            .decode("utf-16le", errors="replace")
            .split("\0")[0]
        )

    def stub(vm, pc, size, data):
        sym = traps[pc]
        a, b, c, d = (vm.reg_read(r) for r in REGS)
        sp = vm.reg_read(UC_ARM_REG_SP)
        result = 0
        if sym == "memset":
            assert (b, c) == (0, 524)
            vm.mem_write(a, bytes(c))
            result = a
        elif sym == "wcsstr":
            idx = text(a).find(text(b))
            result = a + idx * 2 if idx >= 0 else 0
        elif sym == "cellular":
            assert a == api and b == obj + 12 and c == get(sp) == 25
            assert get(d) == 528 and get(d + 4) == 1
            events.append((sym, get(d + 8)))
            result = rc
        elif sym == "RegCreateKeyExW":
            assert a == 0x80000002
            assert (
                text(b)
                == r"Software\Microsoft\Cellular\MVSettings\IMSISpecific\Default\CellUX"
            )
            vm.mem_write(get(sp + 12), word(41))
        elif sym == "RegSetValueExW":
            assert a == 41 and c == 0 and d == 4 and get(sp + 4) == 4
            events.append((text(b), get(get(sp))))
        elif sym == "CloseHandle":
            assert a == 41
        else:
            raise AssertionError(sym)
        vm.reg_write(UC_ARM_REG_R0, result)

    u.hook_add(UC_HOOK_CODE, stub, begin=SHIM, end=SHIM + 4095)
    return call(u, base + 0x2B2C, [args, 0, 0, 0]), events


@unittest.skipUnless(CSP.is_file(), "Prepare RM-892 CspIms.dll")
class ProvisionTests(unittest.TestCase):
    def test_enable_and_disable(self):
        for op, flag in [("Enable", 1), ("Disable", 0)]:
            for rc in [0, 0x80004005]:
                with self.subTest(op=op, rc=rc):
                    self.assertEqual(
                        regaction(op, rc),
                        (
                            rc,
                            [
                                ("cellular", flag),
                                ("VoLTEStatus", 0),
                                ("ShowVoLTEToggle", flag),
                            ],
                        ),
                    )
        code, actions = regaction("Unknown")
        self.assertNotEqual(code, 0)
        self.assertEqual(actions, [])
