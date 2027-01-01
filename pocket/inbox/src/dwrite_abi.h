#pragma once
// These constants for the freestanding module are checked against the
// Windows interface definitions in dwrite_abi.cpp on every ARM build.
namespace dw {
enum {
    CreateTextFormat = 15,
    CreateTextLayout = 18,
    CreateGlyphRunAnalysis = 23,
    SetWordWrapping = 5,
    SetLineSpacing = 10,
    GetAlphaTextureBounds = 3,
    CreateAlphaTexture = 4,
    DrawGlyphRun = 6
};
}
extern "C" int inkMeasure(void* layout, int* width);
extern "C" int inkDraw(void* layout, void* context, void* renderer, float x, float y);
