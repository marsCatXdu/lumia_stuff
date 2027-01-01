"""Exercise the packaged ARM renderer with its own fonts and the optional
DirectWrite route with a test double. Layout, clipping, PNG encoding,
notification submission and state changes always execute on ARM."""

import struct
import zipfile
import zlib
from pathlib import Path
from functools import lru_cache
from PIL import ImageFont
import pefile
from unicorn.arm_const import (
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_D0,
    UC_ARM_REG_D1,
)


@lru_cache(maxsize=24)
def font(size, bold, cjk):
    if cjk:
        path = Path(
            "/usr/share/fonts/opentype/noto/NotoSansCJK-"
            + ("Bold" if bold else "Regular")
            + ".ttc"
        )
        if path.exists():
            return ImageFont.truetype(str(path), size, index=2)
    base = Path("/usr/share/fonts/truetype/open-sans")
    f = base / ("OpenSans-Semibold.ttf" if bold else "OpenSans-Regular.ttf")
    if f.exists():
        return ImageFont.truetype(str(f), size)
    return ImageFont.load_default(size=size)


def unpackPNG(blob, width, height):
    assert blob[:8] == bytes.fromhex("89504e470d0a1a0a") and len(blob) < 200 * 1024
    pos = 8
    parts = {}
    while pos < len(blob):
        size, key = struct.unpack_from(">I4s", blob, pos)
        end = pos + size + 8
        assert zlib.crc32(blob[pos + 4 : end]) == struct.unpack_from(">I", blob, end)[0]
        parts[key] = blob[pos + 8 : end]
        pos = end + 4
    assert pos == len(blob) and parts[b"IEND"] == b""
    assert struct.unpack(">II5B", parts[b"IHDR"]) == (width, height, 8, 3, 0, 0, 0)
    assert parts[b"PLTE"] == b"\xff" * 768 and parts[b"tRNS"] == bytes(range(256))
    buf = zlib.decompress(parts[b"IDAT"])
    assert len(buf) == (width + 1) * height and not any(buf[:: width + 1])
    rows = [buf[y + 1 : y + 1 + width] for y in range(0, len(buf), width + 1)]
    assert any(buf) and not any(rows[0]) and not any(rows[-1])
    return rows


class InkSupport:
    def attachInk(self, package):
        with zipfile.ZipFile(package) as z:
            ink = pefile.PE(data=z.read("TileInk.dll"))
        addr = ink.OPTIONAL_HEADER.ImageBase
        self.u.mem_map(addr, ink.OPTIONAL_HEADER.SizeOfImage)
        self.u.mem_write(addr, ink.get_memory_mapped_image())
        for dll in ink.DIRECTORY_ENTRY_IMPORT:
            for imp in dll.imports:
                self.put(imp.address, self.hook(imp.name.decode()))
        self.inkReturn = self.hook("inkReturn")
        enter = next(
            addr + x.address
            for x in ink.DIRECTORY_ENTRY_EXPORT.symbols
            if x.name == b"DllGetActivationFactory"
        )
        slot = self.alloc(b"")
        assert self.run(enter, self.hs("Other"), slot) == 0x80040111
        assert self.run(enter, self.hs("PocketInbox.TileInk"), slot) == 0
        assert self.invoke(self.get(slot), 6, slot) == 0
        self.inkObject = self.get(slot)
        # Avoid calling the old whole-page method if different versions are mixed.
        page_iid = self.alloc(bytes.fromhex("4d60fb21f756fd439da4553caf473c61"))
        line_iid = self.alloc(bytes.fromhex("57631a2563887248bfe18acd433b4efc"))
        assert self.invoke(self.inkObject, 0, page_iid, slot) == 0x80004002
        assert self.get(slot) == 0
        assert self.invoke(self.inkObject, 0, line_iid, slot) == 0
        assert self.get(slot) == self.inkObject
        self.inkFiles = {}

    def inkCall(self, name, k, a, b, c, d, sp):
        u = self.u

        def give(dest, name, data=None):
            self.put(dest, self.obj(name, data))

        floats = struct.unpack(
            "<ffff",
            struct.pack("<QQ", u.reg_read(UC_ARM_REG_D0), u.reg_read(UC_ARM_REG_D1)),
        )
        if k == "DWriteCreateFactory":
            assert self.markerHandle and self.files[self.marker] == b"\1"

            assert (
                a == 0 and self.read(b, 16).hex() == "5aee59b838d85b4ba2e81adc7d93db48"
            )
            self.factoryCalls = getattr(self, "factoryCalls", 0) + 1
            if self.brokenFont:
                return 0x80004005
            return give(c, "dwFactory")
        if k == "inkReturn":
            lr, top = self.inkSave
            u.reg_write(UC_ARM_REG_SP, top)
            u.reg_write(UC_ARM_REG_LR, lr)
            return a
        if name == "dwFactory" and k == 15:
            assert (
                self.string(b) == "Segoe WP"
                and c == 0
                and d in (400, 600)
                and sp[:2] == [0, 5]
                and self.string(sp[2]) == "en-US"
            )
            return give(sp[3], "dwFormat", (round(floats[0]), d == 600))
        if name == "dwFormat" and k == 5:
            assert b == 1
            return
        if name == "dwFormat" and k == 10:
            assert b == 1 and floats[:2] == (43, 33)
            return
        if name == "dwFactory" and k == 18:
            text = self.read(b, c * 2).decode("utf-16le")
            assert text and len(text.splitlines()) == 1 and floats[:2] == (8192, 64)
            size, bold = self.payload[d]
            f = font(size, bold, any(ord(x) > 0x3000 for x in text))
            return give(sp[0], "dwLayout", (text, f, size))
        # IDWriteTextLayout inherits IDWriteTextFormat. These indices
        # include *all* inherited slots, even for overloaded method names.
        if name == "dwLayout" and k in (49, 51):
            raise AssertionError("Unexpected GetFontStretch/GetUnderline dispatch")
        if name == "dwLayout" and k == 60:  # GetMetrics
            if getattr(self, "interruptInk", False):
                raise InterruptedError("simulated process exit in DirectWrite")
            text, f, size = self.payload[a]
            if getattr(self, "rejectText", None) == text:
                return 0x80004005
            w = f.getlength(text)
            u.mem_write(b, struct.pack("<7fII", 0, 0, w, w, 43, 8192, 64, 1, 1))
            return
        if name == "dwLayout" and k == 58:  # Draw
            # The actual ARM IDWriteTextRenderer callback must call back through
            # IDWriteFactory::CreateGlyphRunAnalysis and composite the mask.
            text, f, size = self.payload[a]
            x, y = map(round, floats[:2])
            self.glyphLog.append((self.get(b + 4) - 1, x, y, size, text))
            top = u.reg_read(UC_ARM_REG_SP)
            self.inkSave = u.reg_read(UC_ARM_REG_LR), top
            u.reg_write(UC_ARM_REG_SP, top - 16)
            self.put(top - 16, a)
            self.put(top - 12, 0)
            self.put(top - 8, 0)
            u.reg_write(
                UC_ARM_REG_D0, struct.unpack("<Q", struct.pack("<ff", x, y + 33))[0]
            )
            u.reg_write(UC_ARM_REG_R0, c)
            u.reg_write(UC_ARM_REG_R1, b)
            u.reg_write(UC_ARM_REG_R2, 0)
            u.reg_write(UC_ARM_REG_R3, a)
            u.reg_write(UC_ARM_REG_LR, self.inkReturn)
            u.reg_write(UC_ARM_REG_PC, self.get(self.get(c) + 6 * 4))
            return c
        if name == "dwFactory" and k == 23:
            assert c == 0 and d in (4, 5) and sp[0] == 0 and floats[0] == 1
            text, f, size = self.payload[b]
            if d == 4 and getattr(self, "rejectNatural", False):
                return 0x80070057
            x, y = map(round, floats[1:3])
            mask, (dx, dy) = f.getmask2(text, mode="L", anchor="ls")
            w, h = mask.size
            l, t = x + dx, y + dy
            return give(sp[1], "dwAnalysis", ((l, t, l + w, t + h), bytes(mask)))
        if name == "dwAnalysis" and k == 3:
            if getattr(self, "monoOnly", False) and b == 1:
                u.mem_write(c, bytes(16))
                return
            assert b == (0 if getattr(self, "monoOnly", False) else 1)
            u.mem_write(c, struct.pack("<4i", *self.payload[a][0]))
            return
        if name == "dwAnalysis" and k == 4:
            assert b == (0 if getattr(self, "monoOnly", False) else 1)
            channels = 3 if b else 1
            (left, top, right, bottom), coverage = self.payload[a]
            l, t, r, end = struct.unpack("<4i", self.read(c, 16))
            assert left <= l < r <= right and top <= t < end <= bottom
            assert sp[0] == (end - t) * (r - l) * channels
            result = bytearray(sp[0])
            view = b"".join(
                coverage[
                    (i - top) * (right - left) + l - left : (i - top) * (right - left)
                    + r
                    - left
                ]
                for i in range(t, end)
            )
            for j in range(channels):
                result[j::channels] = view
            u.mem_write(d, bytes(result))
            return
        raise AssertionError((name, k))

    def collectImages(self, visual):
        v = visual.get("version")
        assert v in ("2", "3") and visual.get("branding") == "none"
        types = {
            "TileSquare71x71Image": ("small", 159, 159),
            "TileSquare150x150Image": ("medium", 336, 336),
            "TileWide310x150Image": ("wide", 691, 336),
        }
        result = {}
        for binding in visual:
            key, w, h = types[binding.get("template")]
            assert binding.tag == "binding" and len(binding) == 1 and key not in result
            child = binding[0]
            assert (
                child.tag == "image"
                and child.get("id") == "1"
                and child.get("alt") == "Pocket Inbox"
            )
            url = child.get("src")
            assert url.startswith(
                "ms-appdata:///local/pocket-" + key[0]
            ) and url.endswith(".png")
            name = url.split("/")[-1]
            blob = self.files[name]
            self.inkFiles[key] = blob
            result[key] = unpackPNG(blob, w, h)
        assert set(result) == (
            {"medium", "wide", "small"} if v == "3" else {"medium", "wide"}
        )
        return result


def exercise(machine, package, fixtures):
    import json

    def logs(m, width, pt):
        return [
            (x, y, text)
            for w, x, y, size, text in m.glyphLog
            if w == width and size == pt
        ]

    def expected(msg):
        # Identical mock phone data except for the displayed text.
        index = 34 - int(msg["title"].split(" ")[-1])
        rows = [
            ("Leah", "Can you call me back?"),
            ("Outlook", "Lab meeting at 2 pm"),
            ("Alex", "I’m on my way"),
            ("微信", "明天早上八点在楼下见，记得带上你的电脑！"),
            ("Calendar", "Slides due tomorrow"),
            ("Signal", "Yes, sounds good!"),
            ("Messages", "I'll come by at six"),
            ("Old", "Eighth row must stay hidden"),
        ]
        if index < len(rows):
            msg["title"], msg["body"] = rows[index]
        return msg

    def new(ui=False):
        m = machine(ui=ui)
        m.attachInk(package)
        m.replacement = expected
        return m

    def hasPixels(rows, x0, x1, y0, y1):
        return any(any(r[x0:x1]) for r in rows[y0:y1])

    # These tests use bytes read from the ARM package. No graphics calls
    # are emulated, and the WinRT DirectWrite component is not present.
    from hashlib import sha256

    with zipfile.ZipFile(package) as archive:
        pages = {
            n.split("/")[-1]: archive.read(n)
            for n in archive.namelist()
            if n.endswith(".bin")
        }

    def local(ui=False):
        m = machine(ui=ui)
        m.files.update(pages)
        m.replacement = expected
        return m

    report = "tileResult.0317"
    localLabel = "Image sent · 7 rows · local font"
    noCOM = " · activation 0x80040154"
    images = localLabel + noCOM
    system = "Image sent · 7 rows · Segoe WP"
    m = local()
    # This is the silent downgrade case in 0.3.12.
    m.settings.update({"tileInk.0312": "paused", "tileError": "0x8007000D"})
    assert m.background() == 0 and m.orders == ["commit", "toast"]
    assert m.tileOrders == [m.orders] and m.badges == [None]
    assert m.inkActivations == 1 and not m.glyphLog and m.settings[report] == images
    assert not m.settings.get("tileError") and len(m.fontReads) == len(set(m.fontReads))
    assert sum(len(pages[k]) for k in m.fontReads) < 1024 * 1024
    # The exact output reviewed with this fixed set of seven sample rows.
    checks = {
        "wide": "b74676f192216cf85c06f6c57c3a1f80d8c8679e76d0bea832f140d32ce08ee3",
        "medium": "2bffa4382fecf326323bf8d1f8b55f06182fc13fb144214ae0d69e74b52295a4",
        "small": "6d2a97a94a32f095279d48d881cf1fc49da3488dfe333b25d99d7329b5dbc775",
    }
    assert {k: sha256(v).hexdigest() for k, v in m.inkFiles.items()} == checks
    for key, w, x in (("medium", 336, 17), ("wide", 691, 187)):
        tile = m.tiles[-1][key]
        for i in range(7):
            y = 17 + i * 43
            assert hasPixels(tile, x, w - 150, y, y + 43)
            if key == "wide":
                assert hasPixels(tile, 17, 167, y, y + 43) and not hasPixels(
                    tile, 167, 187, y, y + 43
                )
        assert hasPixels(tile, w - 64, w - 17, 17, 64) and hasPixels(
            tile, w - 90, w - 17, 275, 318
        )
        assert not hasPixels(tile, w - 80, w - 66, 17, 64) and not hasPixels(
            tile, w - 100, w - 85, 275, 318
        )
    before = m.inkFiles.copy()
    m.msg = fixtures["pages"][2]
    m.minute = 23
    assert (
        m.background() == 0
        and m.settings["tileSlot"] == "0"
        and m.inkFiles["wide"] != before["wide"]
    )
    assert m.tiles[0]["wide"][:275] == m.tiles[1]["wide"][:275]
    print(
        "PASS packaged ARM font pages, real PNGs for all three sizes, seven bilingual rows, empty poll, no DirectWrite"
    )
    # The picker and both native hosts use a stable key independent of
    # versioned diagnostics. The local choice must skip the entire system
    # path, even with a perfectly functional DirectWrite component installed.
    pref = "tileLocalFont"

    def options(values=None, basic=False):
        ui = local(True)
        ui.attachInk(package)
        if values:
            ui.settings.update(values)
        if basic:
            ui.settings["PocketInbox.0317.Basic"] = "yes"
        ui.replacement = lambda row: {**expected(row), "title": "Inbox"}
        ui.launch()
        ui.event("Options")
        if basic:
            assert ui.basic and not ui.playing
        else:
            ui.completeMotion()
        return ui

    picker = options({"tileResult.0315": localLabel})
    assert (
        picker.fontIndex == 0 and not picker.fontWrites and pref not in picker.settings
    )
    assert picker.settings[report] == system
    phone = picker.inkFiles.copy()
    prev = len(picker.tiles)
    guard = picker.guardOps.copy()
    saved = picker.files["mailbox-v1.json"]
    registered = picker.orders.copy()
    activation = picker.inkActivations
    for ignored in (-1, 2, 0):
        picker.fontIndex = ignored
        picker.event("TileFont")
    assert len(picker.tiles) == prev and not picker.fontWrites
    picker.fontIndex = 1
    picker.event("TileFont")
    assert picker.fontWrites == 1 and picker.settings[pref] == "yes"
    assert (
        len(picker.tiles) == prev + 1
        and picker.inkActivations == activation
        and picker.guardOps == guard
    )
    assert (
        picker.settings[report] == localLabel
        and picker.inkFiles != phone
        and picker.fontReads
    )
    assert (
        picker.orders == registered
        and not picker.toasts
        and not hasattr(picker, "thread")
    )
    assert picker.files["mailbox-v1.json"] == saved
    picker.event("Tick")
    assert localLabel in dict(picker.calls)["Stats"] and picker.fontIndex == 1
    picker.event("TileFont")
    assert picker.fontWrites == 1 and len(picker.tiles) == prev + 1
    cached = picker.inkFiles.copy()
    restored = options({pref: picker.settings[pref]})
    assert restored.fontIndex == 1 and restored.inkFiles == cached
    assert (
        not restored.inkActivations
        and not restored.guardOps
        and not restored.fontWrites
    )
    print(
        "PASS native picker, Segoe WP default, immediate offline repaint, unchanged mailbox and persisted Local font"
    )

    bg = local()
    bg.attachInk(package)
    bg.settings[pref] = restored.settings[pref]
    assert bg.background() == 0 and bg.settings[report] == localLabel
    assert (
        not bg.inkActivations and not bg.guardOps and bg.orders == ["commit", "toast"]
    )
    assert {k: sha256(v).hexdigest() for k, v in bg.inkFiles.items()} == checks
    restored.fontIndex = 0
    restored.event("TileFont")
    assert restored.settings[pref] == "no" and restored.inkFiles == phone
    assert restored.settings[report] == system and restored.inkActivations == 1
    bg.settings[pref] = restored.settings[pref]
    bg.msg = fixtures["pages"][2]
    bg.minute = 24
    assert (
        bg.background() == 0
        and bg.settings[report] == system
        and bg.inkActivations == 1
    )
    assert logs(bg, 691, 26)[-1][-1] == "11:24"
    assert len(bg.toasts) == 1 and bg.settings[pref] == "no"
    print(
        "PASS worker honors both choices, exact previous local PNGs on all sizes, empty poll clock with Segoe WP"
    )

    picker = options()
    picker.failFontWrite = True
    picker.fontIndex = 1
    before = len(picker.tiles)
    picker.event("TileFont")
    assert (
        picker.fontIndex == 0
        and pref not in picker.settings
        and len(picker.tiles) == before
    )
    assert "80004005" in dict(picker.calls)["PageStatus"]
    picker.failFontWrite = False
    picker.toggles["LiveTile"] = False
    picker.event("LiveTile")
    before = len(picker.tiles)
    picker.fontIndex = 1
    picker.event("TileFont")
    assert picker.settings["tileOff"] == "yes" and picker.settings[pref] == "yes"
    assert len(picker.tiles) == before and picker.tiles[-1] is None
    assert not any(v for k, v in picker.files.items() if k.endswith(".png"))
    picker.toggles["Previews"] = False
    picker.event("Previews")
    picker.toggles["LiveTile"] = True
    picker.event("LiveTile")
    assert picker.settings[report] == "Image sent · local font"
    assert not hasPixels(picker.tiles[-1]["wide"], 17, 674, 150, 275)
    picker.fontIndex = 0
    picker.event("TileFont")
    assert (
        picker.settings[report] == "Image sent · Segoe WP"
        and picker.settings["countOnly"] == "yes"
    )
    assert not hasPixels(picker.tiles[-1]["wide"], 17, 674, 150, 275)
    print(
        "PASS preference write failure rolls back, live tile off remains off and hidden messages stay hidden"
    )

    picker = options()
    picker.deferInk = True
    picker.fontIndex = 1
    picker.event("TileFont")
    assert picker.pendingInk
    picker.fontIndex = 0
    picker.event("TileFont")
    assert picker.settings[pref] == "no" and picker.pendingInk
    picker.flushInk()
    assert picker.settings[report] == system and picker.inkFiles == phone
    picker.deferInk = False
    picker.event("Tick")
    assert picker.settings[report] == system
    picker = options({pref: "yes"}, basic=True)
    assert picker.toggles["TileFont"] and not picker.inkActivations
    picker.toggles["TileFont"] = False
    picker.event("TileFont")
    assert picker.settings[pref] == "no" and picker.settings[report] == system
    picker.toggles["TileFont"] = True
    picker.event("TileFont")
    assert picker.settings[pref] == "yes" and picker.settings[report] == localLabel
    print(
        "PASS rapid reselection uses latest font and safe settings switch works without ComboBox"
    )

    picker = local(True)
    picker.attachInk(package)
    picker.settings[pref] = "yes"
    picker.files[picker.marker] = b"\\1"
    picker.launch()
    assert not picker.inkActivations and not picker.guardOps
    assert picker.settings[report] == localLabel + ", substitutions"
    picker.event("Options")
    picker.completeMotion()
    assert picker.fontIndex == 1
    picker.fontIndex = 0
    picker.event("TileFont")
    assert picker.inkActivations == 1 and picker.settings[report] == system
    assert picker.files[picker.marker] == b""
    picker.brokenFont = True
    picker.toggles["Previews"] = False
    picker.event("Previews")
    assert "local font" in picker.settings[report] and picker.settings[pref] == "no"
    picker.event("Tick")
    assert picker.fontIndex == 0
    print(
        "PASS explicit font choice survives substitutions, interrupted render and automatic fallback"
    )
    mixed_start = local(True)
    mixed_start.launch()
    # The original inbox also contains a wave emoji. When DirectWrite
    # activation fails, the cached rows must still produce an image.
    assert len(mixed_start.titles) == 32 and mixed_start.inkActivations == 1
    assert mixed_start.settings[report] == localLabel + ", substitutions" + noCOM
    m = local(True)
    m.replacement = lambda row: {**expected(row), "title": "Inbox"}
    m.launch()
    assert (
        len(m.titles) == 32 and m.inkActivations == 1 and m.settings[report] == images
    )
    m.event("Options")
    m.completeMotion()
    assert images in dict(m.calls)["Stats"]
    old = {m.inkFiles["medium"], m.inkFiles["wide"]}
    m.toggles["Previews"] = False
    m.event("Previews")
    assert m.settings[report] == "Image sent · local font" + noCOM
    m.event("Tick")
    assert (
        m.settings[report] in dict(m.calls)["Stats"]
        and "7 rows" not in dict(m.calls)["Stats"]
    )
    assert not any(v in old for k, v in m.files.items() if k.endswith(".png"))
    assert not hasPixels(m.tiles[-1]["wide"], 17, 674, 150, 275)
    assert not hasPixels(m.tiles[-1]["wide"], 17, 520, 275, 318)
    m.toggles["LiveTile"] = False
    m.event("LiveTile")
    assert m.tiles[-1] is None and not any(
        v for k, v in m.files.items() if k.endswith(".png")
    )
    assert "Live tile   Off" in dict(m.calls)["Stats"]
    print(
        "PASS packaged ARM opening and settings, local summary, stale preview erasure and tile off"
    )
    for raw in ["\u2060", "\u200e\u200f", "Test \U0001f600"]:
        m = local()

        def mixed(row):
            first = row["title"].endswith("34")
            row = expected(row)
            if first:
                row["body"] = raw
            return row

        m.replacement = mixed
        m.files[m.marker] = b"\1"
        assert (
            m.background() == 0
            and m.settings[report].startswith(localLabel)
            and not m.inkActivations
        )
        assert hasPixels(m.tiles[-1]["wide"], 187, 520, 17, 64)
        if "Test" in raw:
            assert "substitutions" in m.settings[report] and m.files[m.marker] == b"\1"
        else:
            assert (
                m.settings[report]
                == localLabel + " · paused. Turn live tile off/on to retry."
            )
    m = local()
    m.replacement = lambda row: {**expected(row), "title": "Hey 👋"}
    m.attachInk(package)
    m.brokenFont = True
    assert (
        m.background() == 0
        and m.inkActivations == 1
        and m.settings[report].startswith(localLabel)
    )
    print(
        "PASS invisible notifications, interrupted system renderer and glyph errors preserve local images"
    )
    m = local()
    m.imageSharing = 2
    assert m.background() == 0 and m.settings[report] == images and m.imageSharing == 0
    m = local()
    m.imageSharing = 3
    assert (
        m.background() == 0 and m.settings[report] == "Text tile · wide file 0x80070020"
    )
    print(
        "PASS ARM bounded retry on image sharing violations and visible error on exhaustion"
    )
    m = local()
    m.imageFail = True
    assert (
        m.background() == 0
        and m.settings[report] == "Text tile · medium file 0x80070005"
    )
    assert m.tiles[-1]["wide"][-1].endswith("Synced 11:22") and m.orders == [
        "commit",
        "toast",
    ]
    m.imageFail = False
    m.msg = fixtures["pages"][2]
    assert m.background() == 0 and m.settings[report] == images
    m = local()
    m.files["pf0000.bin"] = b"\xff" * 512
    m.attachInk(package)
    assert (
        m.background() == 0
        and m.settings[report] == system
        and not m.fontReads
        and len(m.inkFiles) == 3
    )
    print(
        "PASS system font avoids bad pack, explicit file failure, text fallback and next-poll image recovery"
    )

    # A rejection in the 0.3.14 settings guard used to stop system
    # activation. Exercise the replacement with both hosts. Its marker
    # must cover activation, glyphs and release, and contain no user data.
    for foreground in (True, False):
        m = local(foreground)
        m.attachInk(package)
        m.settings["tileResult.0314"] = localLabel + " · guard 0x80004003"
        if foreground:
            m.launch()
        else:
            assert m.background() == 0
        assert m.settings[report] == system and m.inkActivations == 1
        assert m.guardSettingCalls == 0 and not m.markerHandle and not m.files[m.marker]
        assert m.guardOps == [
            "open",
            "size",
            "mark",
            "verify",
            "close",
            "clear",
            "close",
        ], m.guardOps
    print(
        "PASS both ARM hosts use the exclusive marker and avoid the old failing settings key"
    )
    for fault, step, code in [
        ("open", "open", "80070005"),
        ("size", "size", "80070005"),
        ("mark", "mark", "80070005"),
        ("short", "mark", "8007000D"),
        ("verify", "verify", "80070005"),
        ("clear", "clear", "80070005"),
    ]:
        m = local()
        m.attachInk(package)
        m.guardFault = fault
        assert (
            m.background() == 0
            and m.orders == ["commit", "toast"]
            and len(m.inkFiles) == 3
        )
        assert not m.markerHandle
        expected_mode = system if fault == "clear" else localLabel
        assert m.settings[report] == expected_mode + f" · guard {step} 0x{code}", (
            m.settings[report]
        )
        assert m.inkActivations == (fault == "clear")
        if fault != "clear":
            assert {k: sha256(v).hexdigest() for k, v in m.inkFiles.items()} == checks
        if fault in ("verify", "clear"):
            assert m.files[m.marker] == b"\1"
            m.guardFault = None
            m.msg = fixtures["pages"][2]
            assert m.background() == 0 and m.inkActivations == (fault == "clear")
            assert "paused" in m.settings[report] and not m.markerHandle
            assert len(m.inkFiles) == 3
    print(
        "PASS guard I/O errors, short writes, unchanged local images and safe fallback after failed cleanup"
    )
    for foreground in (True, False):
        dying = local(foreground)
        dying.attachInk(package)
        dying.interruptInk = True
        try:
            dying.launch() if foreground else dying.background()
        except InterruptedError:
            assert dying.files[dying.marker] == b"\1" and dying.markerHandle
        else:
            raise AssertionError("The renderer never ran")
        other = local(not foreground)
        other.attachInk(package)
        other.files[other.marker] = dying.files[dying.marker]
        if foreground:
            assert other.background() == 0
            assert other.orders == ["commit", "toast"]
        else:
            other.launch()
        assert (
            not other.inkActivations
            and len(other.inkFiles) == 3
            and not other.markerHandle
        )
        assert "paused" in other.settings[report] and other.files[other.marker] == b"\1"
        if not foreground:
            other.event("Options")
            other.completeMotion()
            assert "Turn live tile off/on to retry" in dict(other.calls)["Stats"]
            other.toggles["LiveTile"] = False
            other.event("LiveTile")
            other.toggles["LiveTile"] = True
            other.event("LiveTile")
            assert other.settings[report].endswith("Segoe WP")
            assert not other.files[other.marker] and other.inkActivations == 1
    print(
        "PASS interrupted foreground and background renders keep the seven-row local backup and permit intentional retry"
    )
    m = local(True)
    m.attachInk(package)
    m.launch()
    m.event("Options")
    m.completeMotion()
    m.toggles["LiveTile"] = False
    m.event("LiveTile")
    # An overlapping task owns the exclusive handle. A retry must have
    # no effect on that task's marker, including during the next paint.
    m.markerHandle = 0x123456
    m.files[m.marker] = b"\1"
    previous = m.inkActivations
    m.toggles["LiveTile"] = True
    m.event("LiveTile")
    assert m.markerHandle == 0x123456 and m.files[m.marker] == b"\1"
    assert (
        m.inkActivations == previous and "guard open 0x80070020" in m.settings[report]
    )
    print("PASS overlapping live tile re-enable cannot erase an active worker's marker")

    # Mixed input used to downgrade every line. Make one sender fail,
    # then verify every other pixel, including the two corners, is identical.
    m = local()
    m.attachInk(package)
    assert m.background() == 0 and m.settings[report] == system
    assert m.factoryCalls == 1 and not m.fontReads and len(m.inkFiles) == 3
    baseline = m.tiles[-1]
    fail = local()
    fail.attachInk(package)
    fail.rejectText = "Leah"
    assert (
        fail.background() == 0
        and fail.settings[report] == system + " + local · measure 0x80004005"
    )
    assert fail.factoryCalls == 1 and fail.fontReads
    assert (
        baseline["medium"] == fail.tiles[-1]["medium"]
        and baseline["small"] == fail.tiles[-1]["small"]
    )
    assert any(
        row != replacement
        for row, replacement in zip(baseline["wide"], fail.tiles[-1]["wide"])
    )
    for y, (left, right) in enumerate(zip(baseline["wide"], fail.tiles[-1]["wide"])):
        if 17 <= y < 60:
            assert left[167:] == right[167:]
        else:
            assert left == right
    assert hasPixels(fail.tiles[-1]["wide"], 17, 167, 17, 60)
    m = local(True)
    m.attachInk(package)
    m.launch()
    assert m.settings[report] == system and not m.fontReads
    m.event("Options")
    m.completeMotion()
    assert system in dict(m.calls)["Stats"]
    print(
        "PASS Segoe WP priority with real local pack present, one factory, field fallback isolation in both hosts"
    )
    for mode in ["monoOnly", "rejectNatural"]:
        m = local()
        m.attachInk(package)
        setattr(m, mode, True)
        assert m.background() == 0 and m.settings[report] == system and not m.fontReads
        assert m.tiles[-1]["wide"] == baseline["wide"]
    print(
        "PASS alternate single-channel glyph masks and symmetric rendering when natural mode is unavailable"
    )
    for native in (False, True):
        for principal, variants in [
            (
                "11:22",
                [
                    "\u200e11\u200e:\u200e22\u200e",
                    "\u206611:22\u2069",
                    "\ufeff１１：２２\u200f",
                    "١١:٢٢",
                ],
            ),
            (
                "11:22 PM",
                [
                    "\u200e11:22\u202fPM\u200e",
                    "11:22\u00a0PM",
                    "\u202a11:22\u2009PM\u202c",
                ],
            ),
            ("11:22 AM", ["\u200e11:22\u202fAM\u200f"]),
        ]:
            clean = None
            for value in [principal] + variants:
                m = local()
                if native:
                    m.attachInk(package)
                m.formattedTime = value
                assert m.background() == 0 and m.settings[report] == (
                    system if native else images
                )
                if clean is None:
                    clean = m.inkFiles.copy()
                assert m.inkFiles == clean, (native, ascii(value))
                if native:
                    assert logs(m, 691, 26)[0][2] == principal
                    assert logs(m, 159, 22)[0][2] == principal
    print(
        "PASS matching pixels on all sizes for clean and marked 12/24-hour clocks, both rendering paths"
    )
    m = new()
    assert m.background() == 0 and m.tileOrders == [["commit", "toast"]]
    assert m.badges == [None] and len(m.inkFiles) == 3
    assert m.settings["tileSlot"] == "1"
    assert not m.settings.get("tileError") and "Eighth" not in str(m.glyphLog)
    for key, w in (("medium", 336), ("wide", 691)):
        body = logs(m, w, 30)
        assert len(body) == 7 and [r[1] for r in body] == [
            17 + 43 * i for i in range(7)
        ]
        assert body[0][2].startswith("Can you") and body[-1][2].startswith("I'll")
        assert body[3][2].startswith("明天") and body[3][2].endswith("…")
        tile = m.tiles[-1][key]
        assert hasPixels(tile, w - 65, w - 17, 17, 64) and hasPixels(
            tile, w - 80, w - 17, 275, 318
        )
        for point, label, y in [(38, "33", 17), (26, "11:22", 275)]:
            [(x, t, content)] = logs(m, w, point)
            assert t == y and label == content and x > w - 140
            assert not hasPixels(tile, x - 14, x, y, y + 43)
        for _, y, _ in body:
            assert hasPixels(tile, 17, w - 145, y, y + 43)
    assert [a[2] for a in logs(m, 691, 28)][:4] == ["Leah", "Outlook", "Alex", "微信"]
    assert hasPixels(m.tiles[-1]["small"], 35, 120, 51, 107)
    assert all(not hasPixels(v, 0, 8, 0, len(v)) for v in m.tiles[-1].values())
    assert {name[7] for name in m.files if name.endswith("1.png")} == set("smw")
    print(
        "PASS ARM TileInk.dll, seven rows, newest first, glyph and clock bounds, badge removal, PNG transparency and CRC"
    )
    before = m.inkFiles.copy()
    m.msg = fixtures["pages"][2]
    m.minute = 23
    m.glyphLog.clear()
    assert m.background() == 0 and len(m.toasts) == 1 and m.settings["tileSlot"] == "0"
    for key in before:
        assert (
            m.files["pocket-" + key[0] + "1.png"] == before[key]
            and m.inkFiles[key] != before[key]
        )
    assert logs(m, 691, 26)[0][-1] == "11:23"
    assert m.tiles[0]["wide"][:275] == m.tiles[1]["wide"][:275]
    m.msg = {**m.msg, "stream": "0" * 24}
    old = dict(m.files)
    assert m.background() != 0 and m.files == old and len(m.tiles) == 2
    print(
        "PASS ARM image rotation, successful empty poll changes clock only, failed poll preserves images"
    )
    for bad in ("imageFail", "brokenFont", "rejectV3"):
        m = new()
        setattr(m, bad, True)
        assert (
            m.background() == 0
            and m.orders == ["commit", "toast"]
            and m.badges == [None]
        )
        if bad == "rejectV3":
            assert (
                set(m.tiles[-1]) == {"medium", "wide"} and m.settings["tileSlot"] == "1"
            )
        else:
            assert (
                m.settings["tileError"].startswith("0x")
                and m.tiles[-1]["wide"][0] == "Can you call me back…"
            )
            assert not any(v for f, v in m.files.items() if f.endswith(".png"))
            setattr(m, bad, False)
            m.msg = fixtures["pages"][2]
            assert (
                m.background() == 0
                and not m.settings["tileError"]
                and len(m.inkFiles) == 3
            )
    print(
        "PASS ARM activation, storage and rendering fallback, v2 retry and next-poll recovery"
    )
    # Break execution *inside* the real ARM worker. Start a new process
    # with its saved settings and verify that neither host retries drawing.
    for foreground in (True, False):
        broken = new(foreground)
        broken.interruptInk = True
        try:
            broken.launch() if foreground else broken.background()
        except InterruptedError:
            assert broken.markerHandle and broken.files[broken.marker] == b"\1"
            if foreground:
                assert len(broken.titles) == 32
            else:
                assert broken.orders == ["commit", "toast"]
        else:
            raise AssertionError("Did not reach DirectWrite after loading")
        worker = new()
        worker.settings.update(broken.settings)
        worker.files[worker.marker] = broken.files[broken.marker]
        assert worker.background() == 0 and worker.orders == ["commit", "toast"]
        assert worker.files[worker.marker] == b"\1" and not worker.markerHandle
        assert (
            not worker.glyphLog
            and worker.tiles[-1]["wide"][0] == "Can you call me back…"
        )
        m = new(True)
        m.settings.update(worker.settings)
        m.files[m.marker] = worker.files[worker.marker]
        m.launch()
        assert (
            len(m.titles) == 32 and not m.glyphLog and len(m.tiles[-1]["medium"]) == 4
        )
        m.event("Options")
        m.completeMotion()
        m.toggles["LiveTile"] = False
        m.event("LiveTile")
        assert m.tiles[-1] is None
        m.toggles["LiveTile"] = True
        m.event("LiveTile")
        assert m.glyphLog and not m.files[m.marker] and len(m.inkFiles) == 3
    print(
        "PASS ARM interrupted foreground and background paint, text on restart, explicit image retry"
    )
    m = new(True)
    m.launch()
    assert logs(m, 691, 38)[-1][-1] == "30"
    m.selected = 2
    m.event("All")
    m.completeMotion()
    m.event("Tick")
    assert logs(m, 691, 38)[-1][-1] == "29"
    m.event("MarkUnread")
    m.completeMotion()
    m.event("Tick")
    assert logs(m, 691, 38)[-1][-1] == "30"
    old = set(v for f, v in m.files.items() if f.endswith(".png"))
    m.event("Options")
    m.completeMotion()
    m.glyphLog.clear()
    m.toggles["Previews"] = False
    m.event("Previews")
    assert not any(
        v in old for f, v in m.files.items() if f.endswith(".png") and f[7] != "s"
    )
    assert logs(m, 691, 30)[-1][-1] == "Previews hidden"
    m.toggles["LiveTile"] = False
    m.event("LiveTile")
    assert m.tiles[-1] is None and not any(
        v for f, v in m.files.items() if f.endswith(".png")
    )
    assert set(m.badges) == {None}
    print(
        "PASS ARM foreground repaint, read changes, private summary, preview scrubbing and opt-out"
    )
    for action in ("Clear", "Forget"):
        m = new(True)
        m.deferInk = True
        m.launch()
        assert m.pendingInk and not m.glyphLog
        m.event("Options")
        m.event(action)
        m.event("Accept")
        m.doWork()
        m.flushInk()
        assert not m.glyphLog and m.tiles[-1] is None
    m = new()
    m.switchDuringPublish = "countOnly"
    assert m.background() == 0 and logs(m, 691, 30)[-1][-1] == "Previews hidden"
    assert m.tiles[-2] is None and set(m.badges) == {None}
    print("PASS ARM delayed repaint after clear/unpair and concurrent privacy change")
    m = new()

    def stress(row):
        idx = 34 - int(row["title"].split(" ")[-1])
        row["title"] = "Test " + str(idx)
        row["body"] = [
            "i" * 19 + "😀" + "z",
            "a\n\n b\tc",
            "i" * 19 + "e\u0301" + "z",
            "",
            "i" * 19 + "👩‍💻" + "z",
            "W" * 400,
            "x" * 900,
        ][idx % 7]
        return row

    m.replacement = stress
    m.clockSuffix = " PM"
    assert m.background() == 0
    txt = [a[-1] for a in logs(m, 691, 30)]
    assert (
        txt[0] == "i" * 19 + "😀…"
        and txt[1] == "a b c"
        and txt[2] == "i" * 19 + "e\u0301…"
    )
    assert txt[3] == "Test 3" and txt[4] == "i" * 19 + "👩‍💻…" and txt[5].endswith("…")
    assert logs(m, 336, 26)[-1][-1] == "11:22 PM" and len(txt) == 7
    print(
        "PASS ARM surrogate pairs, combining marks, joined emoji, blank body, ellipsis and 12-hour clock"
    )
    for count in (0, 1, 200):
        m = new()
        m.settings["read"] = "[]"
        items = fixtures["saved"]["items"]
        m.files["mailbox-v1.json"] = json.dumps(
            {
                **fixtures["saved"],
                "items": [dict(items[i % 32], seq=200 - i) for i in range(count)],
                "cursor": 200,
                "more": False,
            }
        ).encode()
        m.msg = fixtures["pages"][2]
        assert m.background() == 0
        if count:
            assert len(logs(m, 691, 30)) == min(count, 7) and logs(m, 691, 38)[-1][
                -1
            ] == str(count)
        else:
            assert logs(m, 691, 30)[-1][-1] == "Inbox empty" and not logs(m, 691, 38)
    print("PASS ARM empty inbox, one notification and three-digit unread total")
