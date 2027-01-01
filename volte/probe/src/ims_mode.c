/* A single optional Windows read when the direct manager GET returns Q3.
 * The 925 driver's item 7 GET returns a typed 528-byte Boolean. It uses
 * the driver's own IMS client. The app never calls the Windows setter. */
#include "platform.h"

typedef void (*Result)(Handle,U32,void *,const Byte *,U32,void *);
typedef void (*Notify)(Handle,U32,const Byte *,U32,void *);
typedef struct {
    U32 (*init)(U32,Result,Notify,U32 *,U32,void *,Wide *,Handle *);
    U32 (*close)(Handle);
    U32 (*get)(Handle,void *,U32,U32);
} Interface;

enum { NONE, PENDING, READING, DONE };
typedef struct { U32 phase,answer; Handle handle; } Slot;
static Slot slots[3];
static U32 cookie,used;
static U32 word(const Byte *p) {
    return p[0] | ((U32)p[1]<<8) | ((U32)p[2]<<16) | ((U32)p[3]<<24);
}
static int claim(Slot *s,U32 next) {
    U32 prev=PENDING;
    return __atomic_compare_exchange_n(&s->phase,&prev,next,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
static void response(Handle h,U32 code,void *context,const Byte *p,U32 n,void *user) {
    Slot *s=0;
    if (user!=&cookie || !h) return;
    for (U32 i=0;i<3;++i) if (context==slots+i) s=slots+i;
    if (!s || __atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)!=PENDING ||
        s->handle!=h || !claim(s,READING)) return;
    s->answer=DM_INVALID;
    if (code==1 && p && n==528 && word(p)==528 && word(p+4)==1 && word(p+8)<=1)
        s->answer=word(p+8);
    if (code==2 && p && n==16 && word(p)==16 && word(p+8)==0x81000001u)
        s->answer=DM_FAILURE;
    __atomic_store_n(&s->phase,DONE,__ATOMIC_RELEASE);
}
static void ignore(Handle h,U32 code,const Byte *p,U32 n,void *cookie_arg) {
    (void)h; (void)code; (void)p; (void)n; (void)cookie_arg;
}

U32 ims_windows_mode(void) {
    if (used>=3) return DM_INVALID;
    Slot *s=&slots[used++];
    Interface a;
    Handle h=0;
    Wide path[PATH_CAP];
    static const Wide name[]=L"\\rilProxy.dll";
    static Wide caller[]=L"LumiaQmiProbe";
    U32 n=GetSystemDirectoryW(path,PATH_CAP);
    if (!n || n>PATH_CAP-sizeof(name)/sizeof(Wide)) return DM_INVALID;
    for (U32 i=0;i<sizeof(name)/sizeof(Wide);++i) path[n+i]=name[i];
    Handle dll=LoadLibraryExW(path,0,0);
    if (!dll) return DM_INVALID;
    a.init=(__typeof__(a.init))GetProcAddress(dll,"RIL_Initialize");
    a.close=(__typeof__(a.close))GetProcAddress(dll,"RIL_Deinitialize");
    a.get=(__typeof__(a.get))GetProcAddress(dll,"RIL_GetDMProfileConfigInfo");
    if (!a.init || !a.close || !a.get ||
        a.init(1,response,ignore,0,0,&cookie,caller,&h) || !h || h==BAD) return DM_INVALID;
    s->handle=h;
    Sleep(400);
    __atomic_store_n(&s->phase,PENDING,__ATOMIC_RELEASE);
    U32 value=DM_INVALID;
    if (!a.get(h,s,0,7)) {
        for (U32 k=0;k<60 && __atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)!=DONE;++k)
            Sleep(25);
        if (__atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)==DONE) value=s->answer;
    }
    claim(s,NONE);
    return a.close(h) ? DM_INVALID : value;
}
