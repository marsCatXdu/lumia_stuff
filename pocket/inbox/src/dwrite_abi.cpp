// Use the actual C vtable, including IDWriteTextFormat's inherited members.
// Pointer-sized COM handles and plain values only across this C boundary.
#include "dwrite_abi.h"
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#define CINTERFACE
#include <dwrite.h>

static_assert(sizeof(void*) == 4 && sizeof(DWRITE_TEXT_METRICS) == 36);
#define CHECK_DW(iface, method)                                                                        \
    static_assert(__builtin_offsetof(iface##Vtbl, method) == dw::method * sizeof(void*))
CHECK_DW(IDWriteFactory, CreateTextFormat);
CHECK_DW(IDWriteFactory, CreateTextLayout);
CHECK_DW(IDWriteFactory, CreateGlyphRunAnalysis);
CHECK_DW(IDWriteTextFormat, SetWordWrapping);
CHECK_DW(IDWriteTextFormat, SetLineSpacing);
CHECK_DW(IDWriteGlyphRunAnalysis, GetAlphaTextureBounds);
CHECK_DW(IDWriteGlyphRunAnalysis, CreateAlphaTexture);
CHECK_DW(IDWriteTextRenderer, DrawGlyphRun);
#undef CHECK_DW
// Keep the OS test double honest about the two dispatch offsets.
static_assert(__builtin_offsetof(IDWriteTextLayoutVtbl, GetMetrics) == 60 * sizeof(void*));
static_assert(__builtin_offsetof(IDWriteTextLayoutVtbl, Draw) == 58 * sizeof(void*));

extern "C" int inkMeasure(void* layout, int* width) {
    if (!layout || !width)
        return E_POINTER;
    auto p = static_cast<IDWriteTextLayout*>(layout);
    DWRITE_TEXT_METRICS m = {};
    HRESULT hr = p->lpVtbl->GetMetrics(p, &m);
    if (FAILED(hr))
        return hr;
    if (m.lineCount != 1 || !(m.width >= 0 && m.width < 8192))
        return HRESULT_FROM_WIN32(ERROR_INVALID_DATA);
    *width = static_cast<int>(m.width + 0.99f);
    return S_OK;
}
extern "C" int inkDraw(void* layout, void* context, void* renderer, float x, float y) {
    if (!layout || !context || !renderer)
        return E_POINTER;
    auto p = static_cast<IDWriteTextLayout*>(layout);
    return p->lpVtbl->Draw(p, context, static_cast<IDWriteTextRenderer*>(renderer), x, y);
}
