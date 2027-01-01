#pragma once
#include "ink.h"

namespace ink {
// A white palette with 256 levels of alpha keeps the app's native accent
// or wallpaper visible. The scanline filter is zero, just like empty pixels.
// Use fixed DEFLATE codes and distance-one runs. No CRT, heap or image codec.
constexpr int MaxWidth = WideWidth, MaxHeight = MediumSide, MaxPNG = 190 * 1024;
static u8 plane[MaxHeight * (MaxWidth + 1)], png[MaxPNG];
static u32 crcTable[256];

struct Encoder {
    unsigned pos, chunkAt, pending, bits, adler, sum;
    bool full;
    void byte(unsigned x) {
        if (pos < MaxPNG)
            png[pos++] = (u8)x;
        else
            full = true;
    }
    void be(unsigned x) {
        byte(x >> 24);
        byte(x >> 16);
        byte(x >> 8);
        byte(x);
    }
    void begin(const char* name) {
        chunkAt = pos;
        be(0);
        for (int i = 0; i < 4; i++)
            byte(name[i]);
    }
    void end() {
        if (full)
            return;
        unsigned n = pos - chunkAt - 8, crc = ~0u;
        for (int i = 0; i < 4; i++)
            png[chunkAt + i] = (u8)(n >> (24 - i * 8));
        for (unsigned i = chunkAt + 4; i < pos; i++)
            crc = (crc >> 8) ^ crcTable[(u8)(crc ^ png[i])];
        be(~crc);
    }
    void emit(unsigned v, unsigned length) {
        pending |= v << bits;
        bits += length;
        while (bits >= 8) {
            byte(pending);
            bits -= 8;
            pending >>= 8;
        }
    }
    void code(unsigned symbol) {
        unsigned n;
        if (symbol < 144) {
            symbol += 48;
            n = 8;
        } else if (symbol < 256) {
            symbol += 256;
            n = 9;
        } else if (symbol < 280) {
            symbol -= 256;
            n = 7;
        } else {
            symbol -= 88;
            n = 8;
        }
        unsigned rev = 0;
        for (unsigned i = 0; i < n; i++) {
            rev = rev * 2 + (symbol & 1);
            symbol >>= 1;
        }
        emit(rev, n);
    }
    void repeat(unsigned length) {
        if (length == 258)
            code(285);
        else {
            static constexpr u16 start[] = {3,  4,  5,  6,   7,   8,   9,   10, 11, 13,
                                            15, 17, 19, 23,  27,  31,  35,  43, 51, 59,
                                            67, 83, 99, 115, 131, 163, 195, 227};
            unsigned i = 0;
            while (i < 27 && length >= start[i + 1])
                i++;
            code(257 + i);
            if (i >= 8)
                emit(length - start[i], i / 4 - 1);
        }
        emit(0, 5); // distance 1
    }
    unsigned encode(unsigned width, unsigned height) {
        if (!crcTable[1])
            for (unsigned i = 0; i < 256; i++) {
                unsigned x = i;
                for (int j = 0; j < 8; j++)
                    x = (x >> 1) ^ ((x & 1) ? 0xedb88320 : 0);
                crcTable[i] = x;
            }
        be(0x89504e47);
        be(0x0d0a1a0a);
        begin("IHDR");
        be(width);
        be(height);
        byte(8);
        byte(3);
        byte(0);
        byte(0);
        byte(0);
        end();
        begin("PLTE");
        for (int i = 0; i < 768; i++)
            byte(255);
        end();
        begin("tRNS");
        for (int i = 0; i < 256; i++)
            byte(i);
        end();
        begin("IDAT");
        byte(0x78);
        byte(1);
        emit(3, 3);
        unsigned size = (width + 1) * height;
        adler = 1;
        for (unsigned i = 0; i < size;) {
            u8 c = plane[i];
            unsigned j = i + 1;
            while (j < size && plane[j] == c && j - i < 259)
                j++;
            unsigned run = j - i;
            code(c);
            if (run >= 4)
                repeat(run - 1);
            else
                for (unsigned k = 1; k < run; k++)
                    code(c);
            // Closed-form Adler sum for identical bytes. The running
            // values are reduced after each run to avoid overflow.
            sum = (sum + run * adler + (run * (run + 1) / 2) * c) % 65521u;
            adler = (adler + run * c) % 65521u;
            i = j;
        }
        code(256);
        if (bits)
            byte(pending);
        be((sum << 16) | adler);
        end();
        begin("IEND");
        end();
        return full ? 0 : pos;
    }
};
} // namespace ink
