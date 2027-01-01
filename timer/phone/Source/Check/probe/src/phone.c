#include "core.h"
static const Guid source_iid = {
    0xcd770614, 0x65c4, 0x426c, {0x94, 0x94, 0x34, 0xfc, 0x43, 0x55, 0x48, 0x62}};
static const Guid view_iid = {
    0xfaab5cd0, 0x8924, 0x45ac, {0xad, 0x0f, 0xa0, 0x8f, 0xae, 0x5d, 0x03, 0x24}};
static const Guid core_iid = {
    0x0aacf7a4, 0x5e1d, 0x49df, {0x80, 0x34, 0xfb, 0x6a, 0x68, 0xbc, 0x5e, 0xd1}};
static const Guid dialog_iid = {
    0x2d161777, 0xa66f, 0x4ea5, {0xbb, 0x87, 0x79, 0x3f, 0xfa, 0x49, 0x41, 0xf2}};
static const Guid info_iid = {0x36, 0, 0, {0xc0, 0, 0, 0, 0, 0, 0, 0x46}};
static Obj *window;
static Wide message[640];
static U32 used;

static void add(const Wide *s) {
    while (*s && used < 639)
        message[used++] = *s++;
    message[used] = 0;
}
static void number(U32 n) {
    Wide v[2] = {0, 0};
    U32 q = (U32)(((unsigned long long)n * 0xcccccccdu) >> 35);
    if (q)
        number(q);
    v[0] = (Wide)('0' + n - 10 * q);
    add(v);
}

static void begin(const Wide *s) {
    used = 0;
    add(s);
}

static HR dialog(Obj *dispatcher) {
    Obj *df = 0, *dlg = 0, *op = 0, *info = 0;
    Handle text = 0, title = 0;
    HR rc = CALL(dispatcher, 7, 3);
    if (!FAIL(rc))
        rc = factory(L"Windows.UI.Popups.MessageDialog", &dialog_iid, &df);
    if (!FAIL(rc))
        rc = string(message, &text);
    if (!FAIL(rc))
        rc = string(L"Lumia Timer Check", &title);
    if (!FAIL(rc))
        rc = CALL(df, 7, text, title, &dlg);
    if (!FAIL(rc))
        rc = CALL(dlg, 15, &op);
    if (!FAIL(rc))
        rc = CALL(op, 0, &info_iid, &info);
    U32 status = 0;
    while (!FAIL(rc) && status == 0) {
        rc = CALL(dispatcher, 7, 3);
        if (!FAIL(rc))
            rc = CALL(info, 7, &status);
        if (!status)
            Sleep(33);
    }
    DROP(info);
    DROP(op);
    DROP(dlg);
    DROP(df);
    WindowsDeleteString(title);
    WindowsDeleteString(text);
    return rc;
}
static const Guid timer_iid = {
    0x38c682fe, 0x9b54, 0x45e6, {0xb2, 0xf3, 0x26, 0x9b, 0x87, 0xa6, 0xf7, 0x34}};
WIN S32 ReadFile(Handle, void *, U32, U32 *, void *);
WIN U32 GetFileSize(Handle, void *);
WIN U32 GetSystemDirectoryW(Wide *, U32);

static void hx(U32 n) {
    Wide v[9];
    for (U32 i = 0; i < 8; ++i)
        v[i] = L"0123456789ABCDEF"[(n >> (28 - 4 * i)) & 15];
    v[8] = 0;
    add(v);
}
/* Whole-file length + CRC32 for identification only. No DLL loading. */
static Byte block[4096];
static int fingerprint(const Wide *name, U32 size, U32 *out) {
    Wide path[260];
    U32 n = GetSystemDirectoryW(path, 260);
    if (n == 0 || n >= 200)
        return 0;
    path[n++] = '\\';
    while (*name && n < 259)
        path[n++] = *name++;
    if (*name)
        return 0;
    path[n] = 0;
    Handle f = CreateFileW(path, 0x80000000u, 7, 0, 3, 0x80, 0);
    if (f == INVALID)
        return 0;
    U32 crc = 0xffffffffu;
    int ok = GetFileSize(f, 0) == size;
    while (ok && size) {
        U32 want = size > sizeof(block) ? sizeof(block) : size, got = 0;
        if (!ReadFile(f, block, want, &got, 0) || got != want) {
            ok = 0;
            break;
        }
        size -= got;
        for (U32 i = 0; i < got; ++i) {
            crc ^= block[i];
            for (U32 j = 0; j < 8; ++j)
                crc = (crc >> 1) ^ ((0u - (crc & 1)) & 0xedb88320u);
        }
    }
    CloseHandle(f);
    *out = ~crc;
    return ok;
}
static void identify(void) {
    U32 x = 0;
    add(L"\nTrigger ");
    if (!fingerprint(L"Windows.ApplicationModel.Background.TimeBroker.dll", 40960, &x))
        add(L"?");
    else if (x == 0xb33d924d)
        add(L"925 live");
    else if (x == 0xcc09f705)
        add(L"v1");
    else if (x == 0xd0494cc0)
        add(L"925 backup");
    else
        hx(x);
    add(L"\nBroker ");
    if (!fingerprint(L"TimeBrokerServer.dll", 192512, &x))
        add(L"?");
    else if (x == 0x6afca5f9)
        add(L"925 live");
    else if (x == 0xe7e03f3a)
        add(L"wake");
    else if (x == 0xe1302a2a)
        add(L"v1");
    else if (x == 0x625d56c4)
        add(L"925 backup");
    else
        hx(x);
    add(L"\nPSM ");
    if (!fingerprint(L"PSMSRV.dll", 122880, &x))
        add(L"?");
    else if (x == 0xa83fd247)
        add(L"925 match");
    else
        hx(x);
}

/* No service registration, file writes, background permission or registry changes. */
static void policy(void) {
    Handle k = 0;
    U32 size = 4, type = 0, period = 0;
    S32 status = RegOpenKeyExW(
        (Handle)0x80000002u,
        L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\BackgroundModel\\Policy", 0, 1, &k);
    if (!status) {
        status = RegQueryValueExW(k, L"PolicyPeriod", 0, &type, (Byte *)&period, &size);
        RegCloseKey(k);
    }
    if (status == 2)
        add(L"missing");
    else if (status) {
        add(L"error ");
        number((U32)status);
    } else if (type != 4 || size != 4)
        add(L"unexpected type");
    else {
        number(period);
        add(L" ms");
    }
}
static void check(Obj *factoryObj, HR status, U32 n) {
    Obj *timer = 0;
    if (!FAIL(status))
        status = CALL(factoryObj, 6, n, 0, &timer);
    add(L"\n");
    number(n);
    add(L" min   ");
    if (!FAIL(status) && timer)
        add(L"accepted");
    else if (FAIL(status)) {
        add(L"0x");
        hx((U32)status);
    } else
        add(L"unavailable");
    DROP(timer);
}
static HR screen(Obj *disp) {
    begin(L"PolicyPeriod\n");
    policy();
    add(L"\n");
    identify();
    add(L"\n\nTimeTrigger");
    Obj *tf = 0;
    HR rc = factory(L"Windows.ApplicationModel.Background.TimeTrigger", &timer_iid, &tf);
    check(tf, rc, 1);
    check(tf, rc, 15);
    DROP(tf);
    add(L"\nNo timer registered.");
    return dialog(disp);
}
static HR class_name(Obj *o, Handle *h) {
    (void)o;
    return string(L"LumiaTimerCheck.App", h);
}
static HR trust(Obj *o, U32 *n) {
    (void)o;
    *n = 0;
    return 0;
}
static HR noop(Obj *o, Handle p) {
    (void)o;
    (void)p;
    return 0;
}
static HR set_window(Obj *o, Obj *w) {
    (void)o;
    CALL(w, 1);
    DROP(window);
    window = w;
    return 0;
}
static HR run_view(Obj *o) {
    (void)o;
    Obj *dispatcher = 0;
    if (!window)
        return (HR)0x80004005;
    HR rc = CALL(window, 9, &dispatcher);
    if (FAIL(rc))
        return rc;
    rc = CALL(window, 18); /* Activate the UI before showing the result. */
    if (!FAIL(rc))
        rc = CALL(dispatcher, 7, 3);
    if (!FAIL(rc)) {
        rc = screen(dispatcher);
    }
    DROP(dispatcher);
    return rc;
}
static HR stop_view(Obj *o) {
    (void)o;
    DROP(window);
    window = 0;
    return 0;
}
static void *view_methods[] = {qi,   retain,     release, iids,     class_name, trust,
                               noop, set_window, noop,    run_view, stop_view};
static Obj view = {view_methods, &view_iid};
static HR create_view(Obj *o, Obj **out) {
    (void)o;
    *out = &view;
    return 0;
}
static void *source_methods[] = {qi, retain, release, iids, class_name, trust, create_view};
static Obj source = {source_methods, &source_iid};

void start(void) {
    Obj *core = 0;
    HR rc = RoInitialize(1); /* RO_INIT_MULTITHREADED */
    if (!FAIL(rc)) {
        rc = factory(L"Windows.ApplicationModel.Core.CoreApplication", &core_iid, &core);
        if (!FAIL(rc))
            rc = CALL(core, 13, &source);
        DROP(core);
        RoUninitialize();
    }
    if (FAIL(rc))
        OutputDebugStringA("LumiaTimerCheck: WinRT activation or UI failed.\r\n");
    ExitProcess(FAIL(rc) ? (U32)rc : 0);
}
