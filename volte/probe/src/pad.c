/* Portrait RM-892 CoreWindow. Use the system DirectX stack and Segoe WP.
 * The picker remains available if this phone cannot create the surface. */
#define _WIN32_WINNT 0x0603
#define WIN32_LEAN_AND_MEAN
#define COBJMACROS
#define INITGUID
#include <windows.h>
#include <d3d11.h>
#include <dxgi1_2.h>
#include <d2d1.h>
#include <dwrite.h>
#include "pad.h"

enum { SMALL, BUTTON, DISPLAY, FIGURE, FONT_COUNT };
static IDXGISwapChain1 *swap;
static ID2D1RenderTarget *canvas;
static ID2D1SolidColorBrush *ink;
static IDWriteTextFormat *font[FONT_COUNT];
typedef HRESULT (WINAPI *MakeContext)(IDXGISurface *,const void *,ID2D1RenderTarget **);

static FARPROC system_api(const WCHAR *name,const char *symbol) {
    WCHAR path[512];
    UINT n=GetSystemDirectoryW(path,512);
    if (!n || n>=490) return NULL;
    path[n++]=L'\\';
    do path[n++]=*name; while (*name++);
    HMODULE h=LoadLibraryExW(path,NULL,0);
    return h ? GetProcAddress(h,symbol) : NULL;
}
#define RELEASE(x) do { if (x) { IUnknown_Release((IUnknown *)(x)); (x)=NULL; } } while (0)
#define REQUIRE(call) do { if (FAILED(call)) goto done; } while (0)
void pad_close(void) {
    if (canvas && swap) {
        static const D2D1_COLOR_F black={0,0,0,1};
        ID2D1RenderTarget_BeginDraw(canvas);
        ID2D1RenderTarget_Clear(canvas,&black);
        if (SUCCEEDED(ID2D1RenderTarget_EndDraw(canvas,NULL,NULL)))
            IDXGISwapChain1_Present(swap,1,0);
    }
    for (U32 i=0;i<FONT_COUNT;++i) RELEASE(font[i]);
    RELEASE(ink); RELEASE(canvas); RELEASE(swap);
}

int pad_open(void *window) {
    __typeof__(&D3D11CreateDevice) make_device=(__typeof__(make_device))system_api(L"d3d11.dll","D3D11CreateDevice");
    MakeContext make_context=(MakeContext)system_api(L"d2d1.dll","D2D1CreateDeviceContext");
    __typeof__(&DWriteCreateFactory) make_text=(__typeof__(make_text))system_api(L"dwrite.dll","DWriteCreateFactory");
    if (!make_device || !make_context || !make_text) return 0;
    static const D3D_FEATURE_LEVEL levels[]={D3D_FEATURE_LEVEL_9_3,D3D_FEATURE_LEVEL_9_1};
    static const DXGI_SWAP_CHAIN_DESC1 cfg={
        .Width=768,.Height=1280,.Format=DXGI_FORMAT_B8G8R8A8_UNORM,
        .SampleDesc={1,0},.BufferUsage=DXGI_USAGE_RENDER_TARGET_OUTPUT,
        .BufferCount=2,.Scaling=DXGI_SCALING_STRETCH,
        .SwapEffect=DXGI_SWAP_EFFECT_FLIP_SEQUENTIAL,.AlphaMode=DXGI_ALPHA_MODE_IGNORE
    };
    static const float sizes[FONT_COUNT]={15,20,32,38};
    static const D2D1_COLOR_F white={1,1,1,1};
    ID3D11Device *gpu=NULL;
    IDXGIDevice *device=NULL;
    IDXGIAdapter *adapter=NULL;
    IDXGIFactory2 *factory=NULL;
    IDXGISurface *surface=NULL;
    IDWriteFactory *text=NULL;
    int ok=0;
    REQUIRE(make_device(NULL,D3D_DRIVER_TYPE_HARDWARE,NULL,D3D11_CREATE_DEVICE_BGRA_SUPPORT,
        levels,2,D3D11_SDK_VERSION,&gpu,NULL,NULL));
    REQUIRE(ID3D11Device_QueryInterface(gpu,&IID_IDXGIDevice,(void **)&device));
    REQUIRE(IDXGIDevice_GetAdapter(device,&adapter));
    REQUIRE(IDXGIAdapter_GetParent(adapter,&IID_IDXGIFactory2,(void **)&factory));
    REQUIRE(IDXGIFactory2_CreateSwapChainForCoreWindow(factory,(IUnknown *)gpu,
        (IUnknown *)window,&cfg,NULL,&swap));
    REQUIRE(IDXGISwapChain1_GetBuffer(swap,0,&IID_IDXGISurface,(void **)&surface));
    REQUIRE(make_context(surface,NULL,&canvas));
    ID2D1RenderTarget_SetDpi(canvas,192.0f,192.0f);
    REQUIRE(ID2D1RenderTarget_CreateSolidColorBrush(canvas,&white,NULL,&ink));
    REQUIRE(make_text(DWRITE_FACTORY_TYPE_SHARED,&IID_IDWriteFactory,(IUnknown **)&text));
    for (U32 i=0;i<FONT_COUNT;++i) {
        REQUIRE(IDWriteFactory_CreateTextFormat(text,L"Segoe WP",NULL,
            i==FIGURE ? DWRITE_FONT_WEIGHT_LIGHT : DWRITE_FONT_WEIGHT_NORMAL,
            DWRITE_FONT_STYLE_NORMAL,DWRITE_FONT_STRETCH_NORMAL,sizes[i],L"en-US",&font[i]));
        REQUIRE(IDWriteTextFormat_SetParagraphAlignment(font[i],DWRITE_PARAGRAPH_ALIGNMENT_CENTER));
        REQUIRE(IDWriteTextFormat_SetWordWrapping(font[i],DWRITE_WORD_WRAPPING_NO_WRAP));
    }
    ok=1;
done:
    RELEASE(text); RELEASE(surface); RELEASE(factory); RELEASE(adapter); RELEASE(device); RELEASE(gpu);
    if (!ok) pad_close();
    return ok;
}

typedef struct { U32 key; D2D1_RECT_F box; const WCHAR *label; U32 style; } Button;
#define KEY(k,x,y,label,f) {k,{x,y,(x)+112,(y)+76},label,f}
static const Button buttons[]={
    {PAD_PEOPLE,{258,24,368,74},L"People",BUTTON},
    KEY('1',16,186,L"1",FIGURE),KEY('2',136,186,L"2",FIGURE),KEY('3',256,186,L"3",FIGURE),
    KEY('4',16,270,L"4",FIGURE),KEY('5',136,270,L"5",FIGURE),KEY('6',256,270,L"6",FIGURE),
    KEY('7',16,354,L"7",FIGURE),KEY('8',136,354,L"8",FIGURE),KEY('9',256,354,L"9",FIGURE),
    KEY('+',16,438,L"+",FIGURE),KEY('0',136,438,L"0",FIGURE),KEY(PAD_ERASE,256,438,L"delete",BUTTON),
    {PAD_CANCEL,{16,552,188,612},L"cancel",BUTTON},
    {PAD_REVIEW,{196,552,368,612},L"review",BUTTON}
};
#define COUNT (sizeof(buttons)/sizeof(buttons[0]))
U32 pad_hit(float x,float y) {
    for (U32 i=0;i<COUNT;++i) {
        const D2D1_RECT_F *r=&buttons[i].box;
        if (x>=r->left && x<r->right && y>=r->top && y<r->bottom) return buttons[i].key;
    }
    return PAD_NONE;
}
static const D2D1_COLOR_F dark={0,0,0,1},tile={0.13f,0.14f,0.15f,1},
    bright={1,1,1,1},faint={0.64f,0.66f,0.68f,1},muted={0.43f,0.45f,0.47f,1},
    accent={0.05f,0.69f,0.84f,1},blue={0,0.38f,0.52f,1};
static void label(const WCHAR *s,U32 style,const D2D1_RECT_F *box,const D2D1_COLOR_F *color,int center) {
    U32 n=0;
    while (s[n]) ++n;
    IDWriteTextFormat_SetTextAlignment(font[style],center ? DWRITE_TEXT_ALIGNMENT_CENTER : DWRITE_TEXT_ALIGNMENT_LEADING);
    ID2D1SolidColorBrush_SetColor(ink,color);
    ID2D1RenderTarget_DrawText(canvas,s,n,font[style],box,(ID2D1Brush *)ink,
                             D2D1_DRAW_TEXT_OPTIONS_CLIP,DWRITE_MEASURING_MODE_NATURAL);
}
int pad_draw(const U16 *digits,U32 down,U32 ready,U32 overflow) {
    static const D2D1_RECT_F head={16,22,253,47},sub={16,43,253,80},
        value={16,84,368,139},hint={16,135,368,174};
    ID2D1RenderTarget_BeginDraw(canvas);
    ID2D1RenderTarget_Clear(canvas,&dark);
    label(L"LUMIA QMI   " LTE_VERSION,SMALL,&head,&accent,0);
#if STATUS_PROBE == 39
    label(L"IP voice test",DISPLAY,&sub,&bright,0);
#else
    label(L"test call",DISPLAY,&sub,&bright,0);
#endif
    label(*digits ? (const WCHAR *)digits : L"enter number",DISPLAY,&value,*digits ? &bright : &muted,0);
    label(overflow ? L"Too many digits. Delete and check." : L"Roaming? Use + and the country code.",SMALL,&hint,&faint,0);
    for (U32 i=0;i<COUNT;++i) {
        const Button *b=&buttons[i];
        int disabled=(b->key==PAD_REVIEW && !ready) || (b->key=='+' && *digits) ||
                     (b->key==PAD_ERASE && !*digits);
        const D2D1_COLOR_F *bg=(!disabled && b->key==down) ? &accent :
            (b->key==PAD_REVIEW && ready ? &blue : &tile);
        ID2D1SolidColorBrush_SetColor(ink,bg);
        ID2D1RenderTarget_FillRectangle(canvas,&b->box,(ID2D1Brush *)ink);
        label(b->label,b->style,&b->box,disabled ? &muted : &bright,1);
    }
    return SUCCEEDED(ID2D1RenderTarget_EndDraw(canvas,NULL,NULL)) &&
        SUCCEEDED(IDXGISwapChain1_Present(swap,1,0));
}
