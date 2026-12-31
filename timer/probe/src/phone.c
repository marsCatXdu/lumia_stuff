/* Foreground-only WP8.1 ARM reader. WinRT host adapted from volte/probe.
 * The sole registry request is KEY_QUERY_VALUE on one fixed key. */
typedef unsigned char Byte;
typedef unsigned short U16;
typedef U16 Wide;
#include "setting.h"
typedef unsigned int U32;
typedef int S32;
typedef void *Handle;
#define WIN __declspec(dllimport)
WIN void Sleep(U32);
WIN void ExitProcess(U32);
WIN void OutputDebugStringA(const char *);
WIN S32 RegOpenKeyExW(Handle, const Wide *, U32, U32, Handle *);
WIN S32 RegQueryValueExW(Handle, const Wide *, U32 *, U32 *, Byte *, U32 *);
WIN S32 RegCloseKey(Handle);

typedef struct { U32 a; U16 b,c; Byte d[8]; } Guid;
typedef struct Obj { void **vt; const Guid *iid; } Obj;
typedef S32 HR;
#define FAIL(x) ((x)<0)
#define CALL(o,i,...) ((HR(*)(Obj *, ...))((o)->vt[i]))((o), ##__VA_ARGS__)
#define DROP(o) do { if (o) CALL(o,2); } while (0)
WIN HR RoInitialize(U32);
WIN void RoUninitialize(void);
WIN HR RoGetActivationFactory(Handle, const Guid *, Obj **);
WIN HR WindowsCreateString(const Wide *, U32, Handle *);
WIN HR WindowsDeleteString(Handle);

static const Guid source_iid={0xcd770614,0x65c4,0x426c,{0x94,0x94,0x34,0xfc,0x43,0x55,0x48,0x62}};
static const Guid view_iid={0xfaab5cd0,0x8924,0x45ac,{0xad,0x0f,0xa0,0x8f,0xae,0x5d,0x03,0x24}};
static const Guid core_iid={0x0aacf7a4,0x5e1d,0x49df,{0x80,0x34,0xfb,0x6a,0x68,0xbc,0x5e,0xd1}};
static const Guid dialog_iid={0x2d161777,0xa66f,0x4ea5,{0xbb,0x87,0x79,0x3f,0xfa,0x49,0x41,0xf2}};
static const Guid info_iid={0x36,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid unknown_iid={0,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid inspect_iid={0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
static const Guid agile_iid={0x94ea2b94,0xe9cc,0x49e0,{0xc0,0xff,0xee,0x64,0xca,0x8f,0x5b,0x90}};

static Obj *window;
static Wide message[640];
static U32 used;

static HR string(const Wide *s, Handle *out) {
    U32 n=0;
    while (s[n]) ++n;
    return WindowsCreateString(s,n,out);
}

static HR factory(const Wide *name, const Guid *iid, Obj **object) {
    Handle type=0;
    HR rc=string(name,&type);
    if (!FAIL(rc)) rc=RoGetActivationFactory(type,iid,object);
    WindowsDeleteString(type);
    return rc;
}

static void add(const Wide *s) {
    while (*s && used<639) message[used++]=*s++;
    message[used]=0;
}
static void number(U32 n) {
    Wide v[2]={0,0};
    U32 q=(U32)(((unsigned long long)n*0xcccccccdu)>>35);
    if (q) number(q);
    v[0]=(Wide)('0'+n-10*q);
    add(v);
}

static void hex32(U32 value) {
    Wide digits[9];
    for (U32 i=0; i<8; ++i)
        digits[i]=L"0123456789ABCDEF"[(value >> (28-4*i)) & 15];
    digits[8]=0;
    add(L"0x"); add(digits);
}

static void read_period(void) {
    Handle key = 0;
    U32 value = 0, type = 0, bytes = sizeof(value);
    S32 rc = RegOpenKeyExW((Handle)0x80000002u, key_path, 0, 1, &key);
    int opened = (rc == 0);
    if (opened) {
        rc = RegQueryValueExW(key, value_name, 0, &type, (Byte *)&value, &bytes);
        RegCloseKey(key);
    }

    add(value_name); add(L"\n\n");
    if (rc == 0 && type == 4 && bytes == sizeof(value)) {
        add(L"REG_DWORD\n"); number(value); add(L" decimal\n"); hex32(value);
        add(L"\n\nConfigured value only.");
        return;
    }

    if (rc == 5) add(L"Access denied");
    else if (rc == 2 && opened) add(L"Value missing in app view");
    else if (rc == 2 || rc == 3) add(L"Key unavailable in app view");
    else if (rc == 234 || rc == 0) add(L"Unexpected type or size");
    else add(L"Registry read failed");
    if (rc != 0) {
        add(opened ? L"\nQuery error " : L"\nOpen error ");
        number((U32)rc);
    } else {
        add(L"\nType "); number(type); add(L", bytes "); number(bytes);
    }
    add(L"\n\nCheck a local SOFTWARE copy.");
}

static HR show(Obj *dispatcher, const Wide *caption) {
    Obj *dialogs=0,*dialog=0,*operation=0,*info=0;
    Handle text=0,title=0;
    HR rc=factory(L"Windows.UI.Popups.MessageDialog",&dialog_iid,&dialogs);
    if (!FAIL(rc)) rc=string(message,&text);
    if (!FAIL(rc)) rc=string(caption,&title);
    if (!FAIL(rc)) rc=CALL(dialogs,7,text,title,&dialog);
    if (!FAIL(rc)) rc=CALL(dialog,15,&operation);
    if (!FAIL(rc)) rc=CALL(operation,0,&info_iid,&info);
    U32 status=0;
    while (!FAIL(rc) && status==0) {
        rc=CALL(dispatcher,7,3); /* ProcessAllIfPresent */
        if (!FAIL(rc)) rc=CALL(info,7,&status);
        if (!status) Sleep(33);
    }
    DROP(info); DROP(operation); DROP(dialog); DROP(dialogs);
    WindowsDeleteString(title); WindowsDeleteString(text);
    return rc;
}

static int same(const Guid *a,const Guid *b) {
    const Byte *x=(const Byte *)a,*y=(const Byte *)b;
    for (U32 i=0;i<sizeof(Guid);++i) if (x[i]!=y[i]) return 0;
    return 1;
}

/* The two framework objects are singletons with process lifetime. */
static HR qi(Obj *o,const Guid *id,Obj **out) {
    *out=0;
    if (same(id,o->iid)||same(id,&unknown_iid)||same(id,&inspect_iid)||same(id,&agile_iid)) {
        *out=o; return 0;
    }
    return (HR)0x80004002;
}
static U32 retain(Obj *o) { (void)o; return 2; }
static U32 release(Obj *o) { (void)o; return 1; }
static HR iids(Obj *o,U32 *n,Guid **p) { (void)o; *n=0; *p=0; return 0; }
static HR class_name(Obj *o, Handle *h) { (void)o; return string(L"LumiaPolicyReader.App",h); }
static HR trust(Obj *o, U32 *n) { (void)o; *n=0; return 0; }
static HR noop(Obj *o, Handle p) { (void)o; (void)p; return 0; }
static HR set_window(Obj *o, Obj *w) {
    (void)o; CALL(w,1); DROP(window); window=w; return 0;
}
static HR run_view(Obj *o) {
    (void)o;
    Obj *dispatcher=0;
    if (!window) return (HR)0x80004005;
    HR rc=CALL(window,9,&dispatcher);
    if (FAIL(rc)) return rc;
    rc=CALL(window,18); /* Activate the UI before showing the result. */
    if (!FAIL(rc)) rc=CALL(dispatcher,7,3);
    if (!FAIL(rc)) {
        used=0;
        read_period();
        rc=show(dispatcher,L"Lumia Policy Reader");
    }
    DROP(dispatcher);
    return rc;
}
static HR stop_view(Obj *o) { (void)o; DROP(window); window=0; return 0; }
static void *view_methods[]={qi,retain,release,iids,class_name,trust,noop,set_window,noop,run_view,stop_view};
static Obj view={view_methods,&view_iid};
static HR create_view(Obj *o, Obj **out) { (void)o; *out=&view; return 0; }
static void *source_methods[]={qi,retain,release,iids,class_name,trust,create_view};
static Obj source={source_methods,&source_iid};

void start(void) {
    Obj *core=0;
    HR rc=RoInitialize(1); /* RO_INIT_MULTITHREADED */
    if (!FAIL(rc)) {
        rc=factory(L"Windows.ApplicationModel.Core.CoreApplication",&core_iid,&core);
        if (!FAIL(rc)) rc=CALL(core,13,&source);
        DROP(core);
        RoUninitialize();
    }
    if (FAIL(rc)) OutputDebugStringA("LumiaPolicyReader: WinRT activation or UI failed.\r\n");
    ExitProcess(FAIL(rc)?(U32)rc:0);
}
