#include "ink.h"
#include "dwrite_abi.h"

// Native in-process WP 8.1 component. DirectWrite handles shaping, bidi
// runs and system font fallback on a background thread with no XAML window.
WIN HR DWriteCreateFactory(u32, const Guid*, O**);
extern "C" void* memset(void* d, int c, unsigned n) {
    auto t = (u8*)d;
    while (n--)
        *t++ = (u8)c;
    return d;
}
extern "C" void* memcpy(void* d, const void* s, unsigned n) {
    auto t = (u8*)d;
    auto p = (const u8*)s;
    while (n--)
        *t++ = *p++;
    return d;
}
extern "C" int _fltused = 0;
namespace ink {
static constexpr Guid DW = {
    0xb859ee5a, 0xd838, 0x4b5b, {0xa2, 0xe8, 0x1a, 0xdc, 0x7d, 0x93, 0xdb, 0x48}};
static constexpr Guid Renderer = {
    0xef8a8135, 0x5cc6, 0x45fe, {0x88, 0x25, 0xc5, 0xa0, 0x72, 0x4e, 0xb8, 0x19}};
static constexpr Guid Snap = {
    0xeaf3a2da, 0xecf4, 0x4d24, {0xb6, 0x44, 0xb3, 0x4f, 0x68, 0x42, 0x02, 0x4b}};
struct Rect {
    int l, t, r, b;
};
struct Clip {
    O* dw;
    int stride, opacity;
    Rect rect;
    int painted;
    HR failure;
    u8* pixels;
};
static u8 coverage[WideWidth * RowHeight * 3];
static HR painterQuery(O* o, const Guid* id, O** out) {
    *out = nullptr;
    if (equal(id, Unknown) || equal(id, Renderer) || equal(id, Snap)) {
        *out = o;
        return 0;
    }
    return (HR)0x80004002;
}
static HR disabled(O*, void*, int* value) {
    *value = 0;
    return 0;
}
static HR transform(O*, void*, float* m) {
    for (int i = 0; i < 6; i++)
        m[i] = (i == 0 || i == 3) ? 1.0f : 0.0f;
    return 0;
}
static HR scale(O*, void*, float* v) {
    *v = 1;
    return 0;
}
static HR glyph(Clip* c, float x, float y, u32 mode, void* glyphs) {
    Ptr analysis;
    // Natural AA keeps vertical stems aligned to scanlines on small text.
    // Some implementations only expose the older symmetric mode or the
    // single-channel mask. Do not reject a whole tile for a blank run.
    HR hr = call(c->dw, dw::CreateGlyphRunAnalysis, glyphs, 1.0f, (void*)nullptr, 4u, mode, x, y,
                 analysis.out());
    if (hr < 0)
        TRY(call(c->dw, dw::CreateGlyphRunAnalysis, glyphs, 1.0f, (void*)nullptr, 5u, mode, x, y,
                 analysis.out()));
    Rect r = {};
    unsigned texture = 1;
    hr = call(analysis, dw::GetAlphaTextureBounds, texture, &r);
    if (hr < 0 || r.r <= r.l || r.b <= r.t) {
        texture = 0;
        r = {};
        HR other = call(analysis, dw::GetAlphaTextureBounds, texture, &r);
        if (other < 0)
            return hr < 0 ? hr : 0;
    }
    if (r.l < c->rect.l)
        r.l = c->rect.l;
    if (r.t < c->rect.t)
        r.t = c->rect.t;
    if (r.r > c->rect.r)
        r.r = c->rect.r;
    if (r.b > c->rect.b)
        r.b = c->rect.b;
    if (r.r <= r.l || r.b <= r.t)
        return 0;
    const unsigned channels = texture ? 3u : 1u;
    const unsigned size = channels * (r.r - r.l) * (r.b - r.t);
    if (size > sizeof(coverage))
        return Bad;
    TRY(call(analysis, dw::CreateAlphaTexture, texture, &r, coverage, size));
    // Collapse subpixels to neutral white alpha before the shell resizes a
    // tile. Keep overlapping marks instead of erasing the base characters.
    const u8* q = coverage;
    for (int py = r.t; py < r.b; py++) {
        u8* p = c->pixels + py * c->stride + 1 + r.l;
        for (int px = r.l; px < r.r; px++, p++, q += channels) {
            unsigned a = texture ? (q[0] + q[1] + q[2] + 1) / 3 : q[0];
            a = (a * c->opacity + 127) / 255;
            if (a > *p)
                *p = (u8)a;
            if (a)
                c->painted++;
        }
    }
    return 0;
}
static HR run(O*, Clip* c, float x, float y, u32 mode, void* glyphs, void*, O*) {
    HR rc = glyph(c, x, y, mode, glyphs);
    if (rc < 0)
        c->failure = rc;
    return rc;
}
static HR noDecoration(O*, Clip*, float, float, void*, O*) {
    return 0;
}
static HR noObject(O*, Clip*, float, float, O*, int, int, O*) {
    return 0;
}
static void* methods[] = {FUNC(painterQuery), FUNC(retain),  FUNC(release), FUNC(disabled),
                          FUNC(transform),    FUNC(scale),   FUNC(run),     FUNC(noDecoration),
                          FUNC(noDecoration), FUNC(noObject)};
static_assert(dw::DrawGlyphRun == 6);
static O renderer = {methods, &Renderer};
static HR format(O* dw, int size, int weight, Ptr& f, bool& uiFont) {
    // IDWriteFactory::CreateTextFormat. Uniform line spacing supplies an
    // identical baseline for the two columns, even with mixed scripts.
    HR rc = call(dw, dw::CreateTextFormat, L"Segoe WP", (O*)nullptr, weight, 0, 5, (float)size,
                 L"en-US", f.out());
    if (rc < 0) {
        uiFont = true;
        TRY(call(dw, dw::CreateTextFormat, L"Segoe UI", (O*)nullptr, weight, 0, 5, (float)size,
                 L"en-US", f.out()));
    }
    TRY(call(f, dw::SetWordWrapping, 1)); // DWRITE_WORD_WRAPPING_NO_WRAP
    return call(f, dw::SetLineSpacing, 1, (float)RowHeight, (float)Baseline);
}
static HR layout(O* dw, O* style, const W* text, Ptr& l, int& w) {
    TRY(call(dw, dw::CreateTextLayout, text, len(text), style, 8192.0f, 64.0f, l.out()));
    return inkMeasure(l.p, &w);
}
// Measure actual shaped runs, not a fixed number of UTF-16 units. A wide
// glyph or a long timestamp can shorten a preview but never cover the clock.
static HR line(O* dw, O* style, Line& target) {
    const W* src = target.text;
    int left = target.left, top = target.top, right = target.right, width = target.width,
        opacity = target.opacity;
    int* alignRight = target.edge;
    target.step = L"measure";
    if (!*src || right - left < 12)
        return 0;
    Ptr l;
    int w;
    TRY(layout(dw, style, src, l, w));
    int limit = right - left;
    if (w > limit) {
        W temp[86];
        int boundaries[84] = {}, n = 0;
        for (int i = 0; src[i] && n < 82;) {
            i += cluster(src + i);
            if (i > 82)
                break;
            boundaries[++n] = i;
        }
        if (!n)
            return 0;
        if (src[boundaries[n - 1]] == 0x2026)
            n--;
        int lo = 0, hi = n;
        while (lo < hi) {
            int mid = (lo + hi + 1) / 2;
            cp(temp, boundaries[mid] + 1, src);
            add(temp, L"…");
            TRY(layout(dw, style, temp, l, w));
            if (w <= limit)
                lo = mid;
            else
                hi = mid - 1;
        }
        cp(temp, boundaries[lo] + 1, src);
        add(temp, L"…");
        TRY(layout(dw, style, temp, l, w));
        if (w > limit)
            return 0;
    }
    if (alignRight) {
        left = right - w;
        *alignRight = left;
    }
    target.step = L"draw";
    Clip clip = {dw, width + 1, opacity, {left, top, right, top + RowHeight}, 0, 0, target.plane};
    TRY(inkDraw(l.p, &clip, &renderer, (float)left, (float)top));
    if (clip.failure < 0) {
        target.step = L"glyph mask";
        return clip.failure;
    }
    target.step = L"empty mask";
    return clip.painted ? 0 : Bad;
}
// All fields in one publication reuse a single factory and one format
// per size. Cache lifetime is controlled by the caller under tile.lock.
static HR draw(O*, SystemFonts* fonts, Line* target) {
    if (!fonts || !target || !target->plane || !target->text ||
        (unsigned)target->face > SmallClockFont ||
        (target->width != WideWidth && target->width != MediumSide && target->width != SmallSide) ||
        target->top < 0 ||
        target->top > (target->width == SmallSide ? SmallSide : MediumSide) - RowHeight ||
        target->left < 0 || target->right > target->width || target->left >= target->right)
        return Bad;
    target->step = L"factory";
    if (!fonts->factory.p)
        TRY(DWriteCreateFactory(0, &DW, fonts->factory.out()));
    Ptr& f = fonts->style[target->face];
    if (!f.p) {
        target->step = L"format";
        static constexpr int sizes[] = {30, 28, 38, 26, 22};
        HR rc = format(fonts->factory, sizes[target->face], target->face == BodyFont ? 400 : 600, f,
                       fonts->uiFont);
        if (rc < 0) {
            f.reset();
            return rc;
        }
    }
    return line(fonts->factory, f, *target);
}
static constexpr Guid Activation = {0x35, 0, 0, {0xc0, 0, 0, 0, 0, 0, 0, 0x46}};
static constexpr W name[] = L"PocketInbox.TileInk";
static HR className(O*, H* out) {
    return stringValue(name, out);
}
#define INK_BASE FUNC(query), FUNC(retain), FUNC(release), FUNC(iids), FUNC(className), FUNC(trust)
static void* painterMethods[] = {INK_BASE, FUNC(draw)};
static O painter = {painterMethods, &Painter};
static HR activate(O*, O** out) {
    *out = &painter;
    return 0;
}
static void* factoryMethods[] = {INK_BASE, FUNC(activate)};
static O server = {factoryMethods, &Activation};
extern "C" HR DllGetActivationFactory(H cls, O** out) {
    *out = nullptr;
    u32 size = 0;
    auto s = WindowsGetStringRawBuffer(cls, &size);
    if (size != (u32)len(name) || !same(s, name))
        return (HR)0x80040111;
    *out = &server;
    return 0;
}
extern "C" HR DllCanUnloadNow() {
    return 1;
}
} // namespace ink
