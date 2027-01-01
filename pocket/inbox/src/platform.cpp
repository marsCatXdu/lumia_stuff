#include "abi.h"
// Small CRT-free substrate. The phone supplies COM and WinRT.
extern "C" void* memcpy(void* d, const void* s, unsigned n) {
    auto t = (u8*)d;
    auto p = (const u8*)s;
    while (n--)
        *t++ = *p++;
    return d;
}
extern "C" void* memset(void* d, int c, unsigned n) {
    auto t = (u8*)d;
    while (n--)
        *t++ = (u8)c;
    return d;
}
extern "C" void* memmove(void* d, const void* s, unsigned n) {
    if (d <= s)
        return memcpy(d, s, n);
    auto t = (u8*)d;
    auto p = (const u8*)s;
    while (n) {
        --n;
        t[n] = p[n];
    }
    return d;
}
WIN H CreateFileW(const W*, u32, u32, H, u32, u32, H);
WIN int ReadFile(H, void*, u32, u32*, H);
WIN int WriteFile(H, const void*, u32, u32*, H);
WIN u32 GetFileSize(H, H);
WIN void GetSystemTime(u16*);
static const H Invalid = (H)-1;
// GetSystemTime is present in the phone's tested native timer app.
// Convert its UTC SYSTEMTIME directly, avoiding desktop FILETIME imports.
static u32 leap(u32 year) {
    if (year & 3)
        return 0;
    // The SYSTEMTIME path below only accepts years from 1970 through 9999.
    for (u32 base = 2000; base <= year; base += 400)
        if (year == base + 100 || year == base + 200 || year == base + 300)
            return 0;
    return 1;
}
u64 now() {
    u16 t[8] = {};
    GetSystemTime(t);
    const u16 first[12] = {0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334};
    if (t[0] < 1970 || t[0] > 9999 || t[1] < 1 || t[1] > 12 || !t[3])
        return 0;
    u32 days = first[t[1] - 1] + t[3] - 1;
    if (t[1] > 2)
        days += leap(t[0]);
    for (u32 y = 1970; y < t[0]; ++y)
        days += 365 + leap(y);
    return (u64)days * 86400000ULL + ((t[4] * 60u + t[5]) * 60u + t[6]) * 1000u + t[7];
}
static HR current(Ptr& app) {
    Ptr f;
    TRY(factory(L"Windows.Storage.ApplicationData", IApplicationDataStatics, f));
    return call(f, 6, app.out());
}
static HR settings(Ptr& map) {
    Ptr app, local, values;
    TRY(current(app));
    TRY(call(app, 10, local.out()));
    TRY(call(local, 8, values.out()));
    return qi(values, SettingsMap, map);
}
HR getSettingString(const W* k, Str& s) {
    Ptr map, value, prop;
    Str key(k);
    TRY(settings(map));
    TRY(call(map, 6, key.h, value.out()));
    TRY(qi(value, IPropertyValue, prop));
    return call(prop, 19, &s.h);
}
HR getSetting(const W* k, W* v, int cap) {
    v[0] = 0;
    Str s;
    TRY(getSettingString(k, s));
    cp(v, cap, s.text());
    return 0;
}
HR putSetting(const W* k, const W* v) {
    Ptr map, p, box;
    Str key(k), s(v);
    u8 replaced = 0;
    TRY(settings(map));
    TRY(factory(L"Windows.Foundation.PropertyValue", IPropertyValueStatics, p));
    TRY(call(p, 18, s.h, box.out()));
    return call(map, 10, key.h, box.p, &replaced);
}
bool yes(const W* k) {
    W v[10];
    return getSetting(k, v, 10) >= 0 && same(v, L"yes");
}
void setStatus(const Store& m, HR rc) {
    W s[170] = {}, stream[30];
    wide(stream, m.stream);
    add(s, stream);
    add(s, L"/");
    number(s, m.cursor);
    add(s, L"/");
    number(s, m.lastOK);
    add(s, L"/");
    number(s, m.lastBackground);
    add(s, L"/");
    number(s, m.lastAttempt);
    add(s, L"/");
    number(s, (u32)rc);
    putSetting(L"native.status", s);
}
void restoreStatus(Store& m, HR& rc) {
    W s[170], stream[30];
    wide(stream, m.stream);
    if (getSetting(L"native.status", s, 170) < 0)
        return;
    W* p = s;
    while (*p && *p != '/')
        ++p;
    if (*p != '/')
        return;
    *p++ = 0;
    if (!same(s, stream))
        return;
    u64 v[5] = {};
    for (int i = 0; i < 5; i++) {
        if (!digit(*p))
            return;
        while (digit(*p))
            v[i] = v[i] * 10 + *p++ - '0';
        if (i != 4 && *p++ != '/')
            return;
    }
    if (*p || v[0] != m.cursor || v[3] < m.lastAttempt)
        return;
    m.lastOK = v[1];
    m.lastBackground = v[2];
    m.lastAttempt = v[3];
    rc = (HR)v[4];
}
using Path = W[260];
static Path local;
// Publish once, before the first post-load paint. Never expose the
// mutable mailbox buffer to a concurrent thread-pool callback.
static Path tilePath;
static u32 tilePathReady;
static HR folderPath(bool installed, Path& path) {
    Ptr app, folder, item, statics;
    Str s;
    if (installed) {
        TRY(factory(L"Windows.ApplicationModel.Package", IPackageStatics, statics));
        TRY(call(statics, 6, app.out()));
        TRY(call(app, 7, folder.out()));
    } else {
        TRY(current(app));
        TRY(call(app, 12, folder.out()));
    }
    TRY(qi(folder, IStorageItem, item));
    TRY(call(item, 12, &s.h));
    int n = len(s.text());
    if (!n || n > 229)
        return Bad;
    copy(path, s.text());
    add(path, L"\\");
    return 0;
}
static HR readFile(const W* path, char* buf, int cap, int& n) {
    n = 0;
    H h = CreateFileW(path, 0x80000000, 1, nullptr, 3, 0x80, nullptr);
    if (h == Invalid)
        return winerr();
    u32 size = GetFileSize(h, nullptr), got = 0;
    HR rc = 0;
    if (!size || size > (u32)cap)
        rc = Bad;
    else if (!ReadFile(h, buf, size, &got, nullptr) || got != size)
        rc = Bad;
    CloseHandle(h);
    n = (int)got;
    buf[n] = 0;
    return rc;
}
bool loadEndpoint(Endpoint& e) {
    Path path;
    int n;
    char buf[70];
    if (folderPath(true, path) < 0)
        return false;
    add(path, L"endpoint.txt");
    return readFile(path, buf, 69, n) >= 0 && parseEndpoint(buf, e);
}
HR loadDisk(char* out, int cap, int& n) {
    Path path;
    copy(path, local);
    add(path, L"mailbox-v1.json");
    HR rc = readFile(path, out, cap, n);
    return rc == Absent ? 0 : rc;
}
static HR waitFor(O* op, u32 start);
// The caller is on the MTA and holds the mailbox lock until rename completes.
// Matches the FileIO + RenameAsync(ReplaceExisting) operation used by 0.2.1.
static HR replaceMailbox() {
    Ptr data, folder, open, file, item, rename;
    Str source(L"mailbox-native.tmp"), dest(L"mailbox-v1.json");
    TRY(current(data));
    TRY(call(data, 12, folder.out()));
    TRY(call(folder, 10, source.h, open.out()));
    TRY(waitFor(open, GetTickCount()));
    TRY(call(open, 8, file.out()));
    TRY(qi(file, IStorageItem, item));
    TRY(call(item, 7, dest.h, 1, rename.out()));
    TRY(waitFor(rename, GetTickCount()));
    return call(rename, 8);
}
HR commit(const char* data, int n) {
    Path tmp;
    copy(tmp, local);
    add(tmp, L"mailbox-native.tmp");
    H h = CreateFileW(tmp, 0x40000000, 0, nullptr, 2, 0x80, nullptr);
    if (h == Invalid)
        return winerr();
    u32 wrote = 0;
    HR rc = WriteFile(h, data, n, &wrote, nullptr) ? 0 : winerr();
    if (!CloseHandle(h) || wrote != (u32)n || rc < 0)
        return rc < 0 ? rc : Bad;
    return replaceMailbox();
}
static constexpr Guid ByteAccess = {
    0x905a0fef, 0xbc53, 0x11df, {0x8c, 0x49, 0, 0x1e, 0x4f, 0xc6, 0x86, 0xda}};
struct Crypto {
    Ptr buffer, engine, key;
    HR open(const Link& l) {
        W hexkey[33];
        wide(hexkey, l.key);
        Str encoded(hexkey), algorithm(L"AES_GCM");
        Ptr providerType, provider, keybytes;
        TRY(factory(L"Windows.Security.Cryptography.CryptographicBuffer", ICryptographicBufferStatics,
                    buffer));
        TRY(factory(L"Windows.Security.Cryptography.Core.CryptographicEngine",
                    ICryptographicEngineStatics, engine));
        TRY(factory(L"Windows.Security.Cryptography.Core.SymmetricKeyAlgorithmProvider",
                    ISymmetricKeyAlgorithmProviderStatics, providerType));
        TRY(call(providerType, 6, algorithm.h, provider.out()));
        TRY(call(buffer, 11, encoded.h, keybytes.out()));
        return call(provider, 8, keybytes.p, key.out());
    }
    HR decode(const Link& l, const Row& r, char* out, int cap, int& n) {
        static W encoded[10925];
        if (!key.p)
            TRY(open(l));
        for (int i = 0; i < r.size; i++)
            encoded[i] = (W)r.box[i];
        encoded[r.size] = 0;
        Str s(encoded);
        Ptr buf, raw, nonce, ct, tag, aad, plain, clear;
        u8* p = nullptr;
        u32 size = 0;
        TRY(call(buffer, 13, s.h, buf.out()));
        TRY(call(buf, 7, &size));
        if (size <= 28 || size > 8192)
            return Bad;
        TRY(qi(buf, ByteAccess, raw));
        TRY(call(raw, 3, &p));
        if (!p)
            return Bad;
        TRY(call(buffer, 9, 12, p, nonce.out()));
        TRY(call(buffer, 9, size - 28, p + 12, ct.out()));
        TRY(call(buffer, 9, 16, p + size - 16, tag.out()));
        TRY(call(buffer, 9, 32, r.id, aad.out()));
        TRY(call(engine, 9, key.p, ct.p, nonce.p, tag.p, aad.p, plain.out()));
        TRY(call(plain, 7, &size));
        if (!size || size > (u32)cap)
            return Bad;
        TRY(qi(plain, ByteAccess, clear));
        TRY(call(clear, 3, &p));
        if (!p)
            return Bad;
        memcpy(out, p, size);
        n = size;
        return 0;
    }
};
static Crypto* crypto;
bool decrypt(const Link& l, const Row& r, char* out, int cap, int& n) {
    return crypto && crypto->decode(l, r, out, cap, n) >= 0;
}
HR runLocked(Work w, LaunchStep step) {
    // Startup can only open a local snapshot. Never wait here on the UI thread.
    if (step && w != Read)
        return Denied;
    if (step)
        step(40, L"local folder");
    TRY(folderPath(false, local));
    if (!__atomic_load_n(&tilePathReady, __ATOMIC_ACQUIRE)) {
        copy(tilePath, local);
        __atomic_store_n(&tilePathReady, 1, __ATOMIC_RELEASE);
    }
    Path path;
    copy(path, local);
    add(path, L"sync.lock");
    H h = Invalid;
    for (int i = 0; i < 60; i++) {
        h = CreateFileW(path, 0xc0000000, 0, nullptr, 4, 0x80, nullptr);
        if (h != Invalid)
            break;
        HR rc = winerr();
        if (rc != Busy || w == Background || step)
            return rc;
        Sleep(100);
    }
    if (h == Invalid)
        return Busy;
    Crypto context;
    crypto = &context;
    HR rc = runJob(w, step);
    crypto = nullptr;
    for (auto& c : typedCode)
        c = 0;
    CloseHandle(h);
    return rc;
}
static HR waitFor(O* op, u32 start) {
    Ptr info;
    TRY(qi(op, IAsyncInfo, info));
    for (;;) {
        u32 state = 0;
        TRY(call(info, 7, &state));
        if (state == 1)
            return 0;
        if (state) {
            HR rc = Bad;
            TRY(call(info, 8, &rc));
            return rc < 0 ? rc : Bad;
        }
        if (GetTickCount() - start >= 11000) {
            call(info, 9);
            return (HR)0x80072ee2;
        }
        Sleep(30);
    }
}
struct Closer {
    O* o;
    ~Closer() {
        Ptr p;
        if (qi(o, IClosable, p) >= 0)
            call(p, 6);
    }
};
HR network(const Link& l, u64 cursor, char* out, int cap, int& n) {
    Ptr base, filter, f, client, headers, uriType, uri, op, response, content, read;
    TRY(create(L"Windows.Web.Http.Filters.HttpBaseProtocolFilter", IHttpBaseProtocolFilter, base));
    TRY(call(base, 7, 0));
    TRY(call(base, 9, 0));
    TRY(qi(base, IHttpFilter, filter));
    TRY(factory(L"Windows.Web.Http.HttpClient", IHttpClientFactory, f));
    TRY(call(f, 6, filter.p, client.out()));
    Closer close{client.p};
    TRY(call(client, 16, headers.out()));
    W host[20], token[36], url[128] = L"https://", auth[48] = L"Bearer ";
    wide(host, l.ip);
    wide(token, l.token);
    add(auth, token);
    add(url, host);
    add(url, L":");
    number(url, l.port);
    add(url, L"/v1/events?after=");
    number(url, cursor);
    Str a(L"Authorization"), v(auth), cc(L"Cache-Control"), nv(L"no-cache, no-store"), address(url), s;
    u8 ok = 0;
    TRY(call(headers, 34, a.h, v.h, &ok));
    if (!ok)
        return Denied;
    TRY(call(headers, 34, cc.h, nv.h, &ok));
    TRY(factory(L"Windows.Foundation.Uri", IUriRuntimeClassFactory, uriType));
    TRY(call(uriType, 6, address.h, uri.out()));
    u32 started = GetTickCount();
    TRY(call(client, 7, uri.p, op.out()));
    TRY(waitFor(op, started));
    TRY(call(op, 10, response.out()));
    Closer releaseResponse{response.p};
    u32 status = 0;
    TRY(call(response, 16, &status));
    if (status != 200)
        return status == 409 ? OldStream : (HR)(0x80190000 | status);
    TRY(call(response, 6, content.out()));
    TRY(call(content, 10, read.out()));
    TRY(waitFor(read, started));
    TRY(call(read, 10, &s.h));
    u32 count = 0;
    const W* p = WindowsGetStringRawBuffer(s.h, &count);
    if (!p || !count || count > (u32)cap || !ascii(p, out, cap + 1) || (u32)len(out) != count)
        return Bad;
    n = count;
    return 0;
}
// Use the same decision for the switch and Sync.dll. IMap.Lookup on phones
// can return S_OK with a null value. Only a confirmed missing key inherits
// the old default. Never override an explicit mute or a failed read.
HR bannerAccess(bool& on) {
    on = false;
    Ptr map, value, prop;
    Str key(L"quiet"), text;
    TRY(settings(map));
    if (!key.h)
        return (HR)0x8007000e;
    u8 present = 1;
    HR has = call(map, 8, key.h, &present); // IMap<HSTRING,IInspectable>.HasKey
    if (has >= 0 && !present) {
        on = true;
        return 0;
    }
    HR rc = call(map, 6, key.h, value.out());
    if (has < 0 && rc == (HR)0x8000000b) {
        on = true; // Lookup can still report E_BOUNDS on earlier implementations.
        return 0;
    }
    TRY(rc);
    TRY(qi(value, IPropertyValue, prop));
    TRY(call(prop, 19, &text.h));
    if (same(text.text(), L"yes"))
        return 0;
    if (!same(text.text(), L"no"))
        return Bad;
    on = true;
    return 0;
}
static constexpr W testKey[] = L"bannerTest.0317";
static constexpr W resultKey[] = L"bannerResult.0317";
static u64 stampValue(const W*& p) {
    u64 n = 0;
    for (int i = 0; i < 15 && digit(*p); ++i)
        n = n * 10 + *p++ - '0';
    return n;
}
bool pendingBannerTest() {
    W raw[24];
    if (getSetting(testKey, raw, 24) < 0)
        return false;
    const W* p = raw;
    u64 since = stampValue(p), t = now();
    return !*p && since && since <= t && t - since < 300000;
}
HR requestBannerTest(bool start) {
    W raw[24] = {};
    if (start) {
        bool on;
        TRY(bannerAccess(on));
        if (!on)
            return Denied;
        u64 t = now();
        if (!t)
            return Bad;
        number(raw, t);
    } else
        copy(raw, L"0");
    return putSetting(testKey, raw);
}
void resetBanner() {
    requestBannerTest(false);
    putSetting(resultKey, L"0/");
}
u64 bannerReport(W* out, int cap) {
    W raw[180];
    out[0] = 0;
    if (getSetting(resultKey, raw, 180) < 0)
        return 0;
    const W* p = raw;
    u64 t = stampValue(p);
    if (!t || *p++ != '/' || !*p)
        return 0;
    cp(out, cap, p);
    return t;
}
// Only timestamps, fixed labels and HRESULTs. Empty polls leave this intact.
static void reportBanner(const W* label, HR code = 0, bool test = false) {
    W result[180] = {};
    number(result, now());
    add(result, test ? L"/Test · " : L"/");
    add(result, label);
    if (code < 0) {
        add(result, L" 0x");
        for (int i = 7; i >= 0; --i) {
            W digit[2] = {L"0123456789ABCDEF"[((u32)code >> (i * 4)) & 15], 0};
            add(result, digit);
        }
    }
    putSetting(resultKey, result);
}
enum class ToastStep { Xml, Create, Show };
static HR toast(O* notifier, const W* xml, ToastStep& step) {
    Ptr io, doc, f, t;
    Str s(xml);
    step = ToastStep::Xml;
    TRY(create(L"Windows.Data.Xml.Dom.XmlDocument", IXmlDocumentIO, io));
    TRY(call(io, 6, s.h));
    TRY(qi(io, IXmlDocument, doc));
    step = ToastStep::Create;
    TRY(factory(L"Windows.UI.Notifications.ToastNotification", IToastNotificationFactory, f));
    TRY(call(f, 6, doc.p, t.out()));
    if (!t.p)
        return (HR)0x80004003;
    step = ToastStep::Show;
    return call(notifier, 6, t.p);
}
static HR notifier(Ptr& n) {
    Ptr manager;
    TRY(factory(L"Windows.UI.Notifications.ToastNotificationManager", IToastNotificationManagerStatics,
                manager));
    TRY(call(manager, 6, n.out()));
    return n.p ? 0 : (HR)0x80004003;
}
void notify(const Message& m, int count) {
    // A real batch wins over a pending diagnostic. Consume the request
    // before sending so a task restart cannot create recurring test toasts.
    bool requested = pendingBannerTest();
    bool test = count == 0;
    if (test && !requested)
        return;
    if (requested) {
        HR clear = requestBannerTest(false);
        if (clear < 0 && test)
            return reportBanner(L"Could not clear test", clear, true);
    }
    bool on;
    HR rc = bannerAccess(on);
    if (rc < 0)
        return reportBanner(L"Read banner switch", rc, test);
    if (!on)
        return reportBanner(L"Off in Pocket Inbox");
    Ptr n;
    rc = notifier(n);
    if (rc < 0)
        return reportBanner(L"Create notifier", rc, test);
    // An older shell may not implement get_Setting. Show remains authoritative.
    u32 block = 0;
    HR policy = call(n, 8, &block);
    if (policy >= 0 && block) {
        const W* reason = block == 1   ? L"Windows disabled this app"
                          : block == 2 ? L"Windows disabled notifications"
                          : block == 3 ? L"Blocked by policy"
                          : block == 4 ? L"Windows reports no toast capability"
                                       : L"Blocked by Windows";
        return reportBanner(reason, 0, test);
    }
    static W xml[1700];
    const bool hidden = test || !live::previews();
    if (test)
        copy(xml, L"<toast><visual><binding template=\"ToastText02\"><text id=\"1\">Pocket Inbox"
                  L"</text><text id=\"2\">Background banner test</text></binding></visual></toast>");
    else
        banner(m, count, hidden, xml, 1700);
    ToastStep step;
    rc = toast(n, xml, step);
    // Fallback only before submission or for a definite argument rejection.
    // Never send twice when Windows might already have accepted the first.
    HR first = rc;
    bool fallback =
        !hidden && rc < 0 && rc != Denied && (step != ToastStep::Show || rc == (HR)0x80070057);
    if (fallback) {
        banner(m, count, true, xml, 1700);
        rc = toast(n, xml, step);
    }
    for (volatile W& ch : xml)
        ch = 0;
    if (rc < 0) {
        const W* stage = step == ToastStep::Xml      ? L"Load XML"
                         : step == ToastStep::Create ? L"Create toast"
                                                     : L"Show failed";
        reportBanner(stage, rc, test);
    } else if (fallback)
        reportBanner(L"Count submitted · preview failed", first);
    else
        reportBanner(L"Submitted to Windows", 0, test);
}

// Read the path into caller-owned memory. Tile painting can overlap a
// foreground poll, so it must not read or change the mailbox's local buffer.
HR tileFolder(W (&folder)[260]) {
    if (!__atomic_load_n(&tilePathReady, __ATOMIC_ACQUIRE))
        return folderPath(false, folder);
    copy(folder, tilePath);
    return 0;
}
HR fontFolder(W (&folder)[260]) {
    return folderPath(true, folder);
}
HR readFontPage(const W* path, u8* buffer, int cap, int& n) {
    return readFile(path, reinterpret_cast<char*>(buffer), cap, n);
}
