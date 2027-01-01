/* WinRT C ABI for the foreground and the in-process background server. */
#pragma once
typedef unsigned char Byte;
typedef unsigned short U16;
typedef U16 Wide;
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

static const Guid unknown_iid={0,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid inspect_iid={0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
static const Guid agile_iid={0x94ea2b94,0xe9cc,0x49e0,{0xc0,0xff,0xee,0x64,0xca,0x8f,0x5b,0x90}};

WIN const Wide *WindowsGetStringRawBuffer(Handle,U32 *);
WIN HR RoActivateInstance(Handle, Obj **);
WIN U32 GetLastError(void);
WIN U32 GetTickCount(void);
WIN Handle CreateFileW(const Wide *,U32,U32,void *,U32,U32,Handle);
WIN S32 CloseHandle(Handle);
#define INVALID ((Handle)0xffffffffu)
#define BAD ((HR)0x80004005)
#define RECORD 83
typedef struct { U32 tick,stamp,error,period; U16 utc[8],local[8]; } Sample;
enum {STAGE_WAIT=0x52020001, STAGE_ENTER=0x52020002, STAGE_SAVED=0x52020003};
HR put_stage(U32 value);
HR get_stage(U32 *value);
void get_clock(Sample *);
void read_policy(Sample *);
void capture(Sample *);
int log_path(Wide *);
U32 append(const Sample *, int);
static inline int equal_string(Handle h, const Wide *s) {
    U32 n=0; const Wide *p=WindowsGetStringRawBuffer(h,&n);
    if (!p) return 0;
    for (U32 i=0;i<n;++i) if (!s[i] || p[i]!=s[i]) return 0;
    return s[n]==0;
}

static HR string(const Wide *s, Handle *out) {
    U32 n=0;
    while (s[n]) ++n;
    return WindowsCreateString(s,n,out);
}

static inline HR factory(const Wide *name, const Guid *iid, Obj **object) {
    Handle type=0;
    HR rc=string(name,&type);
    if (!FAIL(rc)) rc=RoGetActivationFactory(type,iid,object);
    WindowsDeleteString(type);
    return rc;
}

static int same(const Guid *a,const Guid *b) {
    const Byte *x=(const Byte *)a,*y=(const Byte *)b;
    for (U32 i=0;i<sizeof(Guid);++i) if (x[i]!=y[i]) return 0;
    return 1;
}

/* The two framework objects are singletons with process lifetime. */
static inline HR qi(Obj *o,const Guid *id,Obj **out) {
    *out=0;
    if (same(id,o->iid)||same(id,&unknown_iid)||same(id,&inspect_iid)||same(id,&agile_iid)) {
        *out=o; return 0;
    }
    return (HR)0x80004002;
}
static inline U32 retain(Obj *o) { (void)o; return 2; }
static inline U32 release(Obj *o) { (void)o; return 1; }
static inline HR iids(Obj *o,U32 *n,Guid **p) { (void)o; *n=0; *p=0; return 0; }
