"""Optional Linux regeneration of the offline type used for tiles.
Requires Pillow, NumPy and fontTools. Ordinary builds use TileFont.dat as-is.
The runtime reads only the 128-codepoint pages required by a tile.
"""

from pathlib import Path
from collections import defaultdict
import struct

import numpy as np
from fontTools.ttLib import TTFont
from PIL import ImageFont

out = Path(__file__).resolve().parent
root = Path("/usr/share/fonts")
regular = root / "truetype/open-sans/OpenSans-Regular.ttf"
bold = root / "truetype/open-sans/OpenSans-Semibold.ttf"
han = root / "opentype/noto/NotoSansCJK-Regular.ttc"
pages = defaultdict(dict)


def add(path, face, size, style, ranges, bits):
    chars = TTFont(path, fontNumber=face).getBestCmap()
    # Fixed-width Han ideographs need no layout at pack time.
    engine = ImageFont.Layout.BASIC if bits == 2 else ImageFont.Layout.RAQM
    font = ImageFont.truetype(str(path), size, index=face, layout_engine=engine)
    for first, end in ranges:
        for cp in range(first, end):
            if cp not in chars:
                continue
            page = 512 * style + (cp >> 7)
            if (cp & 127) in pages[page]:
                continue
            text = chr(cp)
            mask, (x, y) = font.getmask2(text, mode="L", anchor="ls")
            w, h = mask.size
            a = round(font.getlength(text) * 64)
            if not a or w > 64 or h > 56:
                continue
            v = np.array(mask, dtype=np.uint16)
            v = (v * ((1 << bits) - 1) + 127) // 255
            n = 8 // bits
            padded = np.zeros((len(v) + n - 1) // n, np.uint8)
            for i in range(n):
                part = v[i::n]
                padded[: len(part)] |= (part << (bits * i)).astype(np.uint8)
            header = struct.pack("<HbbBBBB", a, x, y, w, h, bits, 0)
            pages[page][cp & 127] = header + padded.tobytes()


basic = [(32, 127), (160, 256), (0x2000, 0x2080)]
add(
    regular,
    0,
    30,
    0,
    basic + [(256, 0x250), (0x370, 0x530), (0x1E00, 0x1F00), (0x20A0, 0x2200)],
    4,
)
for style, size in enumerate([28, 38, 26, 22], 1):
    add(bold, 0, size, style, basic if style == 1 else [(32, 127), (0x2026, 0x2027)], 4)
add(
    han,
    2,
    30,
    0,
    [
        (0x2190, 0x2300),
        (0x2460, 0x2500),
        (0x25A0, 0x2700),
        (0x3000, 0x3100),
        (0x4E00, 0xA000),
        (0xFF00, 0xFFF0),
    ],
    2,
)
with (out / "TileFont.dat").open("wb") as f:
    for index, glyphs in sorted(pages.items()):
        data = bytearray(256)
        for code, glyph in sorted(glyphs.items()):
            struct.pack_into("<H", data, code * 2, len(data))
            data.extend(glyph)
        assert len(data) < 65536
        f.write(struct.pack("<HH", index, len(data)))
        f.write(data)
print(
    len(pages),
    "pages,",
    sum(map(len, pages.values())),
    "glyphs,",
    (out / "TileFont.dat").stat().st_size,
    "bytes",
)
