#pragma once
#include "data.h"
struct Guid {
    u32 a;
    u16 b, c;
    u8 d[8];
};
#include "ids.h"
struct O {
    void** vt;
    const Guid* iid;
    int action;
};
using H = void*;
#define WIN extern "C" __declspec(dllimport)
WIN HR RoInitialize(u32);
WIN void RoUninitialize();
WIN HR RoGetActivationFactory(H, const Guid*, O**);
WIN HR RoActivateInstance(H, O**);
WIN HR WindowsCreateString(const W*, u32, H*);
WIN HR WindowsDeleteString(H);
WIN const W* WindowsGetStringRawBuffer(H, u32*);
WIN void ExitProcess(u32);
WIN u32 GetTickCount();
WIN u32 GetLastError();
WIN void Sleep(u32);
WIN int CloseHandle(H);
#define TRY(e)                                                                                         \
    do {                                                                                               \
        HR result_ = (e);                                                                              \
        if (result_ < 0)                                                                               \
            return result_;                                                                            \
    } while (0)
#define FUNC(x) reinterpret_cast<void*>(x)
template <typename... A> HR call(O* o, int index, A... args) {
    if (!o)
        return (HR)0x80004003;
    return ((HR(*)(O*, A...))o->vt[index])(o, args...);
}
inline HR winerr() {
    return (HR)(0x80070000u | (GetLastError() & 65535));
}
struct Ptr {
    O* p;
    Ptr() : p(nullptr) {}
    Ptr(const Ptr&) = delete;
    Ptr& operator=(const Ptr&) = delete;
    ~Ptr() { reset(); }
    void reset() {
        if (p)
            call(p, 2);
        p = nullptr;
    }
    O** out() {
        reset();
        return &p;
    }
    operator O*() const { return p; }
};
struct Str {
    H h = nullptr;
    Str() = default;
    explicit Str(const W* s) { WindowsCreateString(s, len(s), &h); }
    Str(const Str&) = delete;
    ~Str() {
        if (h)
            WindowsDeleteString(h);
    }
    const W* text() const {
        u32 n;
        auto s = WindowsGetStringRawBuffer(h, &n);
        return s ? s : L"";
    }
};
inline HR factory(const W* name, const Guid& id, Ptr& f) {
    Str s(name);
    return RoGetActivationFactory(s.h, &id, f.out());
}
inline HR qi(O* o, const Guid& id, Ptr& p) {
    return call(o, 0, &id, p.out());
}
inline HR create(const W* name, const Guid& id, Ptr& dest) {
    Str s(name);
    Ptr o;
    TRY(RoActivateInstance(s.h, o.out()));
    return qi(o, id, dest);
}
inline bool equal(const Guid* a, const Guid& b) {
    if (!a || a->a != b.a || a->b != b.b || a->c != b.c)
        return false;
    for (int i = 0; i < 8; i++)
        if (a->d[i] != b.d[i])
            return false;
    return true;
}
inline u32 retain(O*) {
    return 2;
}
inline u32 release(O*) {
    return 1;
}
inline HR query(O* o, const Guid* g, O** p) {
    *p = nullptr;
    if (equal(g, Unknown) || equal(g, *o->iid) || equal(g, Agile) || equal(g, Inspectable)) {
        *p = o;
        return 0;
    }
    return (HR)0x80004002;
}
inline HR iids(O*, u32* n, Guid** p) {
    *n = 0;
    *p = nullptr;
    return 0;
}
inline HR trust(O*, int* n) {
    *n = 0;
    return 0;
}
inline HR stringValue(const W* s, H* out) {
    return WindowsCreateString(s, len(s), out);
}
HR getSetting(const W*, W*, int);
HR getSettingString(const W*, Str&);
HR putSetting(const W*, const W*);
bool yes(const W*);
HR runLocked(Work, LaunchStep step = nullptr);
HR tileFolder(W (&folder)[260]);

HR fontFolder(W (&folder)[260]);
HR readFontPage(const W* path, u8* buffer, int cap, int& n);
