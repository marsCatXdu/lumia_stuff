#pragma once
#include "ink.h"
#include "tilepng.h"

namespace ink {
// Draw the same white envelope shape as the static tile. The WP symbol
// font can lack U+2709, which would otherwise appear as a missing character.
static void envelope() {
    // The mark stays between the count and time, including three-digit counts.
    for (int y = 0; y < 56; y++)
        for (int x = 0; x < 84; x++) {
            int u = x < 42 ? x : 83 - x;
            int delta = 4 * y - 3 * u;
            int opacity = delta < 0 ? -delta : delta;
            int a = (u < 5 || y < 5 || y >= 51 || opacity < 11)
                        ? 255
                        : (opacity < 16 ? (16 - opacity) * 51 : 0);
            plane[(y + 51) * (SmallSide + 1) + 1 + x + 37] = (u8)a;
        }
}
// A single geometry for the packaged glyphs and the system shaper.
template <class WriteLine>
static HR compose(const Page* page, int kind, const u8** out, u32* size, WriteLine put) {
    const bool small = kind == 0, wide = kind == 2;
    const int width = small ? SmallSide : (wide ? WideWidth : MediumSide),
              height = small ? SmallSide : MediumSide;
    for (int i = 0; i < (width + 1) * height; i++)
        plane[i] = 0;
    const int pad = small ? 9 : Padding;
    const int end = width - pad;
    const int y = small ? 8 : Padding;
    const int last = small ? 110 : y + 6 * RowHeight;
    int readLeft = end, timeLeft = end;
    TRY(put(CountFont, page->number, pad, y, end, width, 255, &readLeft));
    TRY(put(small ? SmallClockFont : ClockFont, page->clock, pad, last, end, width, 255, &timeLeft));
    if (small) {
        // Small keeps the envelope and the flat count. No shell badge.
        envelope();
    } else if (!page->count) {
        TRY(put(SenderFont, L"Pocket Inbox", pad, y, end - (readLeft == end ? 0 : end - readLeft + 14),
                width));
        TRY(put(BodyFont, *page->number ? L"Previews hidden" : page->summary, pad, y + RowHeight, end,
                width, 255));
    } else {
        for (int i = 0; i < page->count; i++) {
            int right = end;
            if (i == 0 && readLeft < end)
                right = readLeft - Padding;
            if (i == 6 && timeLeft < end)
                right = timeLeft - Padding;
            int left = pad;
            int top = y + i * RowHeight;
            if (wide && *page->item[i].who) {
                TRY(put(SenderFont, page->item[i].who, pad, top, SenderRight, width, 255));
                left = MessageLeft;
            }
            TRY(put(BodyFont, page->item[i].text, left, top, right, width));
        }
    }
    Encoder e = {};
    *size = e.encode(width, height);
    if (!*size)
        return Bad;
    *out = png;
    return 0;
}
} // namespace ink
