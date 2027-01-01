#pragma once
#include "abi.h"

// Private, synchronous in-process ABI. The caller owns the strings. The tile
// file lock protects the renderer's output until WriteFile completes.
namespace ink {
// The new interface paints one field at a time. Reject the pre-0.3.14 page ABI.
constexpr Guid Painter = {0x251a6357, 0x8863, 0x4872, {0xbf, 0xe1, 0x8a, 0xcd, 0x43, 0x3b, 0x4e, 0xfc}};
constexpr int Rows = 7, Limit = 20;
// Two medium tiles across the 925 Start screen. Use integer positions
// and size the text at the output resolution, before it is rasterized.
constexpr int WideWidth = 691, MediumSide = 336, SmallSide = 159;
constexpr int RowHeight = 43, Baseline = 33, Padding = 17, SenderRight = 167, MessageLeft = 187;
enum Face { BodyFont, SenderFont, CountFont, ClockFont, SmallClockFont };
// One caller-owned session per foreground repaint or background poll.
// No font pointers or message strings survive it. These types never
// cross the process boundary or appear in the public WinRT metadata.
struct SystemFonts {
    Ptr factory, style[5];
    bool uiFont = false;
};
struct Line {
    Face face;
    const W* text;
    int left, top, right, width, opacity;
    int* edge;
    u8* plane;
    const W* step;
};
struct Typesetter {
    Ptr server;
    SystemFonts fonts;
    int systemLines = 0, localLines = 0;
    bool localReady = false, substitutions = false;
    HR localResult = 0, systemError = 0;
    const W* failure = nullptr;
};
struct Item {
    W who[40], text[80];
};
struct Page {
    Item item[Rows];
    W clock[48], summary[48], number[8];
    int count;
};

// Keep UTF-16 pairs, common combining marks, emoji modifiers and joined
// emoji together at both the character limit and the pixel-width cutoff.
inline u32 scalar(const W* p) {
    if (*p >= 0xd800 && *p <= 0xdbff && p[1] >= 0xdc00 && p[1] <= 0xdfff)
        return 0x10000 + ((*p - 0xd800) << 10) + p[1] - 0xdc00;
    return *p;
}
inline bool continuation(u32 c) {
    return (c >= 0x300 && c <= 0x36f) || (c >= 0x1ab0 && c <= 0x1aff) || (c >= 0xfe00 && c <= 0xfe0f) ||
           (c >= 0x1f3fb && c <= 0x1f3ff) || (c >= 0x20d0 && c <= 0x20ff) ||
           (c >= 0xe0100 && c <= 0xe01ef) || (c >= 0x3099 && c <= 0x309a);
}
inline int cluster(const W* s) {
    u32 c = scalar(s);
    int n = c > 65535 ? 2 : 1;
    if (c >= 0x1f1e6 && c <= 0x1f1ff && scalar(s + n) >= 0x1f1e6 && scalar(s + n) <= 0x1f1ff)
        n += 2;
    while (s[n]) {
        c = scalar(s + n);
        if (c == 0x200d && s[n + 1])
            c = scalar(s + (++n));
        else if (!continuation(c))
            break;
        n += c > 65535 ? 2 : 1;
    }
    return n;
}
} // namespace ink

namespace localtype {
// The bitmap pack is opened lazily, only for a field that needs it.
HR draw(ink::Typesetter&, const ink::Page&, int kind, const u8** out, u32* size);
void reset();
} // namespace localtype
