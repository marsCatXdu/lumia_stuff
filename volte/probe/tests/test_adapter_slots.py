"""Follow both temporary startup allocations into the RM-892 LTE selector.

Each guest is an isolated ARM miniport. Its linked lists, client state,
transaction completions, APNs and assigned indices are synthetic.
"""

import unittest

from test_activation import Activation
from test_arm import REGS, tlv, word
from test_config import WWAN
from test_connection import ADAPTER, BODY, TXN, Model, encode, fields, get
from test_idl import DLL, MBB
from test_secondary import EMPTY, LTE, system
from test_status import OK, error
from test_wms import SP
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R5,
    UC_ARM_REG_R6,
    UC_ARM_REG_SP,
)


class Initialized(Activation):
    def hook(self, u, pc, size, data):
        if (pc == self.base + 0x765C and u.reg_read(REGS[2]) == 0x27) or (
            pc == self.base + 0x7448 and get(u, TXN + 0x28) == 0x27
        ):
            return Model.hook(self, u, pc, size, data)
        return super().hook(u, pc, size, data)

    def initialize_slots(self, packets):
        u = self.u
        self.message = 0x27
        # Model the initial 0xFF bytes and an idle transaction queue.
        u.mem_write(ADAPTER + 0x883C, b"\xff" * 7)
        u.reg_write(UC_ARM_REG_R5, ADAPTER)
        u.reg_write(UC_ARM_REG_R6, self.base + 0x42170)
        u.reg_write(UC_ARM_REG_SP, SP)
        pc = self.base + 0xF729
        requests = []
        for wire in packets:
            u.mem_write(TXN, bytes(256))
            u.mem_write(TXN + 0x2C, word(BODY))
            u.mem_write(BODY, bytes(4096))
            u.emu_start(pc, self.base + 0xF7F8, count=30000)
            assert u.reg_read(UC_ARM_REG_PC) == self.base + 0x7448
            requests.append(fields(encode(0x27, bytes(u.mem_read(BODY, 4096)))))
            ctx = u.context_save()
            stack = bytes(u.mem_read(SP - 0x1000, 0x1300))
            self.response(0x27, wire)
            u.mem_write(SP - 0x1000, stack)
            u.context_restore(ctx)
            u.reg_write(UC_ARM_REG_R0, 0)
            pc = u.reg_read(UC_ARM_REG_LR)
        u.emu_start(pc, self.base + 0xF7F8, count=30000)
        assert u.reg_read(UC_ARM_REG_PC) == self.base + 0xF7F8
        assert get(u, ADAPTER + 0x883E) & 0xFF == 255
        return requests, bytes(u.mem_read(ADAPTER + 0x8841, 2))


def assigned(kind, index):
    return OK + tlv(1, bytes([kind, index]))


@unittest.skipUnless(
    all(p.is_file() for p in (MBB, WWAN, DLL)), "Prepare RM-892 inputs"
)
class SlotTests(unittest.TestCase):
    def test_factory_pair(self):
        m = Initialized({})
        requests, ids = m.initialize_slots((assigned(0, 5), assigned(1, 103)))
        self.assertEqual(
            requests,
            [
                {1: b"\0", 0x11: b"\3", 0x14: b"APN", 0x8F: b"\0"},
                {1: b"\1", 0x8F: b"\0", 0xA1: b"APN", 0xA2: b"\2", 0xA8: b"\3"},
            ],
        )
        self.assertEqual(ids, bytes([5, 103]))

    def test_assigned_indices_flow_to_both_misses(self):
        for kind, indices in [(0, (3, 12)), (1, (5, 119))]:
            m = Initialized({9: error(3)})
            _, ids = m.initialize_slots([assigned(k, j) for k, j in enumerate(indices)])
            self.assertEqual(ids, bytes(indices))
            if kind == 0:
                m.gpp[6] = error(3)
            msg, body = m.activate(wire=system(LTE, EMPTY), keep_cached=True)
            self.assertEqual(msg, 0x28)
            self.assertEqual(body[1], bytes([kind, indices[kind]]))

    def test_failed_allocation(self):
        m = Initialized({})
        _, ids = m.initialize_slots((assigned(0, 5), error(3)))
        self.assertEqual(ids, bytes([5, 255]))
        msg, body = m.activate(wire=system(LTE, EMPTY), keep_cached=True)
        self.assertEqual(msg, 0x28)
        self.assertEqual(body[1], bytes([1, 255]))
