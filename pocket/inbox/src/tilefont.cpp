#include "tilelayout.h"

// Directly linked into both ARM hosts. No optional activation factory, font
// service, XAML window or runtime font parser is needed for the fallback.
// tile.lock protects all scratch memory from preparation through publication.
namespace localtype {
using namespace ink;
struct Glyph {
    u32 key;
    const u8* data;
    bool visited;
};
static Glyph requests[384];
static int used;
static u8 packed[160 * 1024], block[40001];
static unsigned end;
static bool partial;
static unsigned word(const u8* p) {
    return p[0] | (p[1] << 8);
}
static u32 key(Face face, u32 cp) {
    // Shared East Asian and extended glyphs. Separate sizes for Western
    // body text, sender, unread count and both clock sizes.
    if (cp > 65535)
        return 0x25a1;
    if (cp >= 127 && cp != 0x2026 && !(face == SenderFont && (cp < 256 || cp / 128 == 0x40)))
        face = BodyFont;
    return ((u32)face << 16) | cp;
}
static Glyph* find(u32 code) {
    for (int i = 0; i < used; i++)
        if (requests[i].key == code)
            return &requests[i];
    return nullptr;
}
static HR request(Face face, const W* p) {
    while (*p) {
        int units = cluster(p);
        u32 cp = scalar(p);
        if (cp > 65535 || units > 1)
            partial = true;
        u32 code = key(face, cp);
        if (!find(code)) {
            if (used == (int)(sizeof(requests) / sizeof(requests[0])))
                return Bad;
            requests[used++] = {code, nullptr, false};
        }
        p += units;
    }
    return 0;
}
static HR load(const W* root, u32 page) {
    W file[260];
    copy(file, root);
    add(file, L"Assets\\pf");
    for (int shift = 12; shift >= 0; shift -= 4) {
        int at = len(file);
        if (at >= 254)
            return Bad;
        file[at] = L"0123456789abcdef"[(page >> shift) & 15];
        file[at + 1] = 0;
    }
    add(file, L".bin");
    int n = 0;
    HR result = readFontPage(file, block, sizeof(block), n);
    if (result < 0 && page == 0)
        return result;
    if (result >= 0 && n < 256)
        return Bad;
    // Read a given page once, even when several rows use different
    // characters from it. Copy only the requested glyphs into the cache.
    for (int i = 0; i < used; i++) {
        Glyph& g = requests[i];
        if ((g.key >> 7) != page)
            continue;
        g.visited = true;
        int start = result < 0 ? 0 : (int)word(block + 2 * (g.key & 127));
        if (!start) {
            partial = true;
            continue;
        }
        if (start < 256 || start > n - 8)
            return Bad;
        const u8* src = block + start;
        unsigned w = src[4], h = src[5], bits = src[6];
        if (!word(src) || word(src) > 4096 || w > 64 || h > 56 || (bits != 2 && bits != 4))
            return Bad;
        unsigned size = 8 + (w * h * bits + 7) / 8;
        if (size > (unsigned)(n - start) || size > sizeof(packed) - end)
            return Bad;
        g.data = packed + end;
        for (unsigned j = 0; j < size; ++j)
            packed[end++] = src[j];
    }
    return 0;
}
void reset() {
    for (int i = 0; i < used; i++)
        requests[i] = {};
    used = 0;
    end = 0;
    partial = false;
}
static HR prepare(const Page& p) {
    reset();
    W root[260];
    TRY(fontFolder(root));
    TRY(request(BodyFont, L" …"));
    TRY(request(SenderFont, L"…"));
    TRY(request(CountFont, p.number));
    TRY(request(ClockFont, p.clock));
    TRY(request(SmallClockFont, p.clock));
    TRY(request(ClockFont, L"…"));
    TRY(request(SmallClockFont, L"…"));
    if (!p.count) {
        TRY(request(SenderFont, L"Pocket Inbox"));
        TRY(request(BodyFont, *p.number ? L"Previews hidden" : p.summary));
    }
    for (int i = 0; i < p.count; ++i) {
        TRY(request(BodyFont, p.item[i].text));
        TRY(request(SenderFont, p.item[i].who));
    }
    for (int i = 0; i < used; i++)
        if (!requests[i].visited)
            TRY(load(root, requests[i].key >> 7));
    if (partial && !find(0x25a1)) {
        TRY(request(BodyFont, L"□"));
        TRY(load(root, 0x25a1 >> 7));
    }
    if (!find(0x2026)->data)
        return Bad;
    return partial ? 1 : 0;
}
static const u8* match(Face face, u32 cp) {
    Glyph* g = find(key(face, cp));
    if (g && g->data)
        return g->data;
    Glyph* square = find(0x25a1);
    return square && square->data ? square->data : find(0x2026)->data;
}
static void glyph(const u8* p, int start, int top, int left, int right, int width, int opacity) {
    int x0 = start + (signed char)p[2], y0 = top + Baseline + (signed char)p[3];
    unsigned w = p[4], h = p[5], bits = p[6], mask = (1u << bits) - 1;
    p += 8;
    for (unsigned y = 0; y < h; y++) {
        int py = y0 + (int)y;
        if (py < top || py >= top + RowHeight)
            continue;
        u8* row = plane + py * (width + 1) + 1;
        for (unsigned x = 0; x < w; x++) {
            int px = x0 + (int)x;
            if (px < left || px >= right)
                continue;
            unsigned pos = (y * w + x) * bits;
            unsigned v = (p[pos >> 3] >> (pos & 7)) & mask;
            unsigned a = (v * (bits == 2 ? 85u : 17u) * opacity + 127u) / 255u;
            if (row[px] < a)
                row[px] = (u8)a;
        }
    }
}
static HR localLine(Typesetter& type, Face face, const W* text, int left, int top, int right, int width,
                    int opacity, int* edge) {
    if (!*text || right - left < 12)
        return 0;
    const u8* pieces[84];
    int n = 0, advance = 0, limit = (right - left) * 64;
    for (const W* p = text; *p; p += cluster(p)) {
        if (n >= 83)
            return Bad;
        u32 cp = scalar(p);
        const Glyph* request = find(key(face, cp));
        if (cp > 65535 || cluster(p) > 1 || !request || !request->data) {
            type.substitutions = true;
            // Keep a missing glyph out of the clock even if a locale
            // returned an unfamiliar period marker.
            if (face == ClockFont || face == SmallClockFont)
                continue;
        }
        auto piece = match(face, cp);
        if (advance + (int)word(piece) > limit) {
            const u8* dots = match(face, 0x2026);
            while (n && advance + (int)word(dots) > limit)
                advance -= word(pieces[--n]);
            if (advance + (int)word(dots) <= limit) {
                pieces[n++] = dots;
                advance += word(dots);
            }
            break;
        }
        pieces[n++] = piece;
        advance += word(piece);
    }
    if (edge)
        *edge = left = right - ((advance + 63) >> 6);
    int x = 0;
    for (int i = 0; i < n; i++) {
        glyph(pieces[i], left + ((x + 32) >> 6), top, left, right, width, opacity);
        x += word(pieces[i]);
    }
    return 0;
}
static HR field(Typesetter& type, const Page& page, Face f, const W* text, int left, int top, int right,
                int width, int opacity, int* edge) {
    if (!*text || right - left < 12)
        return 0;
    HR rc = type.systemError;
    if (type.server.p && (type.fonts.factory.p || rc >= 0)) {
        Line target{f, text, left, top, right, width, opacity, edge, plane, L"system font"};
        rc = call(type.server, 6, &type.fonts, &target);
        if (rc >= 0) {
            type.systemLines++;
            return 0;
        }
        if (!type.failure) {
            type.systemError = rc;
            type.failure = target.step;
        }
        // Roll back this field only. DirectWrite may have emitted some
        // runs before failing on an emoji or unsupported script.
        int x = edge ? *edge : left;
        if (x < left || x > right)
            x = left;
        for (int y = top; y < top + RowHeight; ++y)
            for (int xx = x; xx < right; ++xx)
                plane[y * (width + 1) + 1 + xx] = 0;
        if (edge)
            *edge = right;
    }
    if (!type.localReady) {
        type.localResult = prepare(page);
        type.localReady = true;
    }
    if (type.localResult < 0)
        return rc < 0 ? rc : type.localResult;
    type.localLines++;
    return localLine(type, f, text, left, top, right, width, opacity, edge);
}
HR draw(Typesetter& type, const Page& p, int kind, const u8** out, u32* size) {
    if (kind < 0 || kind > 2 || p.count < 0 || p.count > Rows)
        return Bad;
    return compose(&p, kind, out, size,
                   [&](Face f, const W* s, int x, int y, int r, int w, int a = 255, int* e = nullptr) {
                       return field(type, p, f, s, x, y, r, w, a, e);
                   });
}
} // namespace localtype
