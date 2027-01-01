"""0.38 ARM entry, dialog and one-call tests. Synthetic touch and radio only."""

import struct
import unittest

from test_arm import REGS, tlv
from test_call_watch import row, snapshot
from test_destinations import MAXIMUM, US, select
from test_directory import Q_PATH
from test_lte_trial import DIAL, END, NAS, REJECT, Original, Sim, TapEnd, serving
from test_status import OK
from test_stock import DLL
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_S0


def key(k):
    if k in "123456789+0<":
        n = "123456789+0<".index(k)
        return 72 + 120 * (n % 3), 224 + 84 * (n // 3)
    return {"P": (302, 50), "R": (270, 580), "C": (100, 580), "_": (10, 530)}[k]


class Touch:
    variant = "Keypad"
    scale = 1.0

    def setup(self, case="normal"):
        super().setup(case)
        select(self, US, US)
        self.serving = serving(home=0, mcc=310)
        self.handlers = {}
        self.tap(US + "R")
        self.draws = []
        self.picker = False
        self.hidden = 0
        self.offscreen = 0
        self.reviewed = False
        self.events = 0

    def tap(self, seq):
        self.steps = [(event, key(ch)) for ch in seq for event in (46, 48)]

    def obj(self, kind):
        # Reserve the full window / render target vtables. Reuse method
        # traps and fixed graphics objects to model many repaints.
        if kind not in ("Window", "Canvas"):
            return super().obj(kind)
        base = self.next_obj
        self.next_obj += 256
        self.put(base, base + 4)
        for i in range(59):
            self.put(base + 4 + i * 4, self.trap(f"{kind}.{i}"))
        return base

    def dispatch(self, name, a, b, c, d, p):
        def send(ptr, kind):
            self.put(ptr, self.obj(kind))
            return 0

        def coords(ptr):
            return struct.unpack("<4f", self.u.mem_read(ptr, 16))

        if name == "Window.7":
            self.u.mem_write(
                b, struct.pack("<4f", 0, 0, 384 * self.scale, 640 * self.scale)
            )
            return 0
        if name == "Window.17":
            self.u.mem_write(b, bytes([int(not self.hidden)]))
            if self.hidden:
                self.hidden -= 1
                self.offscreen += 1
            return 0
        if name in ("Window.46", "Window.48"):
            if self.case == "no-touch" and name == "Window.48":
                return -1
            event = int(name[-2:])
            self.handlers[event] = b
            self.u.mem_write(c, struct.pack("<Q", 0x1234567800000000 + event))
            return 0
        if name in ("Window.47", "Window.49"):
            event = int(name[-2:]) - 1
            assert (c, d) == (event, 0x12345678)
            del self.handlers[event]
            return 0
        if name == "Dispatcher.7" and self.handlers:
            self.events += 1
            if self.case == "hide" and self.events == 4:
                self.hidden = 1
                return 0
            assert self.steps, "Missing a touch or early exit"
            event, self.pos = self.steps.pop(0)
            delegated = self.handlers[event]
            self.ret = self.u.reg_read(UC_ARM_REG_LR)
            self.u.reg_write(UC_ARM_REG_LR, self.trap("after-touch"))
            self.u.reg_write(REGS[1], 0)
            self.u.reg_write(REGS[2], self.obj("Args"))
            self.u.reg_write(UC_ARM_REG_PC, self.get(self.get(delegated) + 12))
            return delegated
        if name == "after-touch":
            assert a == 0
            self.u.reg_write(UC_ARM_REG_LR, self.ret)
            return 0
        if name == "Args.6":
            return send(b, "Point")
        if name == "Point.7":
            self.u.mem_write(b, struct.pack("<ff", *(v * self.scale for v in self.pos)))
            return 0
        if name == "Point.9":
            self.put(b, 7)
            return 0

        if name == "LoadLibraryExW" and self.string(a).lower().endswith(
            ("d3d11.dll", "d2d1.dll", "dwrite.dll")
        ):
            assert self.string(a).startswith("C:\\Windows\\System32\\")
            return 0 if self.case == "no-graphics" else 0x4300
        if name == "GetProcAddress" and a == 0x4300:
            return self.trap(self.string(b, False))
        if name == "D3D11CreateDevice":
            assert (a, b, c, d) == (0, 1, 0, 32)
            assert p[1:3] == [2, 7]
            return send(p[3], "Device")
        if name == "Device.0":
            return send(c, "Dxgi")
        if name == "Dxgi.7":
            return send(b, "Adapter")
        if name == "Adapter.6":
            return send(c, "Graphics")
        if name == "Graphics.16":
            assert c and not p[0]
            assert struct.unpack("<12I", self.u.mem_read(d, 48)) == (
                768,
                1280,
                87,
                0,
                1,
                0,
                32,
                2,
                0,
                3,
                3,
                0,
            )
            return send(p[1], "Swap")
        if name == "Swap.9":
            return send(d, "Surface")
        if name == "D2D1CreateDeviceContext":
            return send(c, "Canvas")
        if name == "DWriteCreateFactory":
            return send(c, "Write")
        if name == "Write.15":
            assert self.string(b) == "Segoe WP"
            size = struct.unpack(
                "<f", struct.pack("<I", self.u.reg_read(UC_ARM_REG_S0))
            )[0]
            assert size in (15, 20, 32, 38), (size, p)
            if not hasattr(self, "sizes"):
                self.sizes = {}
            rc = send(p[3], "Font")
            self.sizes[self.get(p[3])] = int(size)
            return rc
        if name in ("Font.4", "Font.5", "Canvas.51", "Canvas.48", "Canvas.49"):
            return 0
        if name == "Font.3":
            self.align = b
            return 0
        if name == "Canvas.8":
            return send(d, "Brush")
        if name == "Brush.8":
            self.color = coords(b)
            return 0
        if name == "Canvas.47":
            self.frame = []
            return 0
        if name == "Canvas.17":
            self.frame.append(("box", coords(b), self.color))
            return 0
        if name == "Canvas.27":
            s = self.string(b)
            assert c == len(s)
            self.frame.append(
                ("text", coords(p[0]), self.color, s, self.sizes[d], self.align)
            )
            return 0
        if name == "Swap.8":
            self.draws.append(self.frame)
            return 0
        return super().dispatch(name, a, b, c, d, p)

    def ui(self, name, a, b, c, d):
        if name == "Picker2.7":
            self.picker = True
        if name == "PickOp.8":
            self.hidden = 6 if self.case == "late" else 0
        if name == "MessageDialog.7":
            assert not self.handlers and not self.hidden
        if name == "Operation.8" and self.titles[-1] == "Confirm one call":
            self.reviewed = True
            if self.case == "leave":
                self.hidden = 1
            assert [self.labels[x] for x in self.buttons] == ["Cancel", "Call"]
            assert self.config == ["Dialog.10", "Dialog.12"]
            assert self.dialogs[-1].splitlines()[0] == f"Call {self.expected_display}?"
            assert "Roaming and international rates" in self.dialogs[-1]
            assert not self.trace
            self.put(b, self.buttons[0 if self.case == "decline" else 1])
            return 0
        return super().ui(name, a, b, c, d)


class Device(Touch, Sim):
    pass


class Client(Touch, Original):
    pass


class Manual(Touch, TapEnd):
    pass


class KeypadTests(unittest.TestCase):
    def check(self, t, value=US, code=0):
        log = t.execute()
        self.assertEqual(t.exit, code, t.msg)
        self.assertTrue(t.reviewed)
        self.assertEqual(t.trace.count(DIAL), 1)
        self.assertLessEqual(t.trace.count(END), 1)
        self.assertEqual(t.titles[-1], "Lumia QMI Probe 0.38")
        self.assertFalse(t.handlers)
        self.assertNotIn(value, log + "".join(t.debug) + t.dialogs[-1])
        image = t.u.mem_read(
            t.pe.OPTIONAL_HEADER.ImageBase, t.pe.OPTIONAL_HEADER.SizeOfImage
        )
        for encoding in ("ascii", "utf-16le"):
            self.assertFalse(value.encode(encoding) in image)
        return t.dialogs[-1]

    def test_roaming(self):
        t = Device()
        self.assertIn("NAS OK  R1", self.check(t))
        self.assertFalse(t.picker)
        self.assertEqual(t.titles[0], "Confirm one call")
        self.assertEqual(t.draws[-1], [])
        self.assertTrue(any(len(x) > 3 and x[3] == US for x in t.draws[-2]))

    def test_slide_off_and_interrupt(self):
        t = Device()
        t.tap(US + "RC")
        t.steps[-3] = (48, key("_"))
        t.execute()
        self.assertFalse(t.reviewed or t.trace or t.opens)

    def test_country_neutral(self):
        for mcc in (525, 310, 234, 460):
            t = Device()
            t.serving = serving(mcc=mcc)
            self.assertIn("NAS OK  R0", self.check(t))
        t = Device()
        t.serving = OK + tlv(1, bytes((1, 1, 1, 2, 1, 8)))
        self.assertIn("NAS OK  R?", self.check(t))

    def test_edit_and_scale(self):
        for scale in (1.0, 1.25, 2.0):
            t = select(Device(), MAXIMUM, MAXIMUM)
            t.scale = scale
            t.tap("_<+1+R4<" + MAXIMUM[2:] + "0R<2R")
            self.check(t, MAXIMUM)
            self.assertFalse(t.steps)
            self.assertFalse(t.picker)
            self.assertTrue(
                any(
                    len(x) > 3 and x[3].startswith("Too many")
                    for image in t.draws
                    for x in image
                )
            )

    def test_cancel_or_broken_ui(self):
        for case, seq in [
            ("normal", "123RC"),
            ("normal", US + "C"),
            ("decline", US + "R"),
            ("hide", US + "R"),
            ("leave", US + "R"),
            ("no-end", US + "R"),
            ("too-early", US + "R"),
        ]:
            with self.subTest(case=case, seq_len=len(seq)):
                t = Device(case)
                t.tap(seq)
                t.execute()
                self.assertFalse(
                    t.trace or t.opens or t.handlers or hasattr(t, "worker")
                )

    def test_people_and_graphics_fallback(self):
        for case in ("late", "no-graphics", "no-touch"):
            t = Device(case)
            t.tap("P")
            self.check(t)
            self.assertTrue(t.picker)
            self.assertEqual(t.offscreen, 6 if case == "late" else 0)
        for case in ("picker-null", "picker-back", "none", "two"):
            t = Device(case)
            t.tap("P")
            t.execute()
            self.assertIn("No call.", t.msg)
            self.assertFalse(t.reviewed or t.trace or t.opens or t.handlers)

    def test_wrong_network_and_busy(self):
        for packet in (
            serving(reg=0),
            serving(rat=5),
            serving()[:-1],
            serving() + tlv(16, b"\x01"),
            OK + tlv(1, bytes((1, 1, 0, 2, 1, 8))),
        ):
            t = Device()
            t.serving = packet
            t.execute()
            self.assertEqual(t.trace, [NAS])
            self.assertIn("No call", t.msg)
        for case in ("busy", "stale"):
            t = Device(case)
            if case == "busy":
                t.pre = snapshot(row())
            t.execute()
            self.assertNotIn(DIAL, t.trace)

    def test_end_and_rejection(self):
        t = Device()
        t.rows = []
        t.response = REJECT
        self.assertIn("Dial Q14", self.check(t, code=2))
        self.assertNotIn(END, t.trace)
        t = Manual()
        t.interleave()
        self.assertEqual(t.trace.count(DIAL), 1)
        self.assertEqual(t.trace.count(END), 1)
        self.assertIn("Stop OK tap", t.dialogs[-1])
        t = Device()
        t.rows = []
        t.after = snapshot(row(1))
        self.assertIn("Stop OK auto", self.check(t, code=3))
        self.assertEqual(t.end_at, 15000)

    @unittest.skipUnless(DLL.is_file() and Q_PATH.is_file(), "Prepare QCCI and QMUX")
    def test_factory(self):
        t = Client()
        self.check(t)
        self.assertEqual([(sid, msg) for sid, msg, _ in t.frames], t.trace)
