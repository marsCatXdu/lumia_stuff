/* WP8.1 RM-892. No name registration, modem requests or connection acquisition. */
#include "platform.h"

typedef struct {
    U32 internal, transferred, offset, high;
    Handle event;
} Overlapped;
_Static_assert(sizeof(Overlapped)==20, "WP8.1 ARM OVERLAPPED");

WIN U32 CancelIoEx(Handle, Overlapped *);
WIN U32 GetOverlappedResult(Handle, Overlapped *, U32 *, U32);
WIN Handle CreateEventW(void *, U32, U32, const Wide *);

enum { INVALID_DATA=13, ABORTED=995, INCOMPLETE=996, PENDING=997, NOT_FOUND=1168 };
static U32 error(void) {
    U32 n=GetLastError();
    return n ? n : INVALID_DATA;
}

/* Two separate manual-reset events, as in the 1520 server. One run per process.
 * Keep buffers valid even if cancellation is still outstanding on exit. */
static Overlapped ops[2];
static U32 used[2];
static U32 started;

static void notifications(Host *out) {
    static const U32 codes[]={0x12201b,0x122017}; /* event, data */
    Handle ipc=CreateFileW(L"\\\\.\\IPC",0xc0000000u,3,0,3,0x40000000u,0);
    if (ipc==BAD) { out->open_error=error(); return; }
    U32 pending[2]={0,0};
    for (U32 i=0; i<2; ++i) {
        Notification *n=&out->wait[i];
        ops[i].event=CreateEventW(0,1,0,0);
        if (!ops[i].event) { n->error=error(); continue; }
        if (!DeviceIoControl(ipc,codes[i],0,0,0,0,&used[i],&ops[i])) {
            U32 e=error();
            if (e!=PENDING) { n->error=e; continue; }
            pending[i]=1;
        }
        n->issued=1;
    }
    for (U32 i=0; i<2; ++i) {
        if (pending[i] && !CancelIoEx(ipc,&ops[i])) {
            U32 e=error();
            if (e!=NOT_FOUND) out->wait[i].error=e; /* completion can race */
        }
    }
    for (U32 i=0; i<2; ++i) {
        Notification *n=&out->wait[i];
        Handle ev=ops[i].event;
        if (pending[i]) {
            WaitForSingleObject(ev,1500);
            if (!GetOverlappedResult(ipc,&ops[i],&used[i],0)) {
                U32 e=error();
                if (e==ABORTED) n->aborted=1;
                else {
                    n->error=e;
                    if (e==INCOMPLETE) continue; /* OS reclaims event at process exit */
                }
            }
        }
        if (ev && !CloseHandle(ev) && !n->error) n->error=error();
    }
    if (!CloseHandle(ipc)) out->open_error=error();
}

/* Mirror the candidate-only prefix of the RM-892 CmOemUtil routine. Only
 * these six functions are looked up. Session requirements are temporary. */
typedef struct {
    U32 (*init)(void);
    void (*deinit)(void);
    Handle (*create)(void);
    U32 (*requirements)(Handle,const U32 *,U32);
    U32 (*first)(Handle,const Wide *,U32,Handle *);
    U32 (*close)(Handle);
} Manager;

static U32 load_manager(Manager *api) {
    Wide path[PATH_CAP];
    static const Wide name[]=L"\\CmNet.dll";
    U32 n=GetSystemDirectoryW(path,PATH_CAP);
    if (!n) return error();
    if (n>PATH_CAP-sizeof(name)/sizeof(*name)) return 122;
    for (U32 i=0;i<sizeof(name)/sizeof(*name);++i) path[n+i]=name[i];
    Handle dll=LoadLibraryExW(path,0,0);
    if (!dll) return error();
#define RESOLVE(field,sym) do { \
    api->field=(__typeof__(api->field))GetProcAddress(dll,#sym); \
    if (!api->field) return error(); \
} while (0)
    RESOLVE(init,CmApiInit);
    RESOLVE(deinit,CmApiDeinit);
    RESOLVE(create,CmCreateSession);
    RESOLVE(requirements,CmSetRequirements);
    RESOLVE(first,CmGetFirstCandidateConnection);
    RESOLVE(close,CmCloseSession);
#undef RESOLVE
    return 0;
}

static U32 candidates(Log log, Host *out) {
    static const Wide *const names[]={
        L"Internet",L"IMS-probe.invalid-v4",L"IMS-ims-v4",L"IMS-ims-v6"
    };
    static const U32 criteria[]={4,1,3,2,1};
    Manager api;
    out->load_error=load_manager(&api);
    event(log,"cm_load_error",(S32)out->load_error);
    if (out->load_error) return 1;
    out->init=api.init()!=0;
    event(log,"cm_init",(S32)out->init);
    if (!out->init) return 1;
    U32 failed=0;
    for (U32 i=0; i<4; ++i) {
        Candidate *c=&out->cm[i];
        event(log,"candidate_index",(S32)i);
        c->attempted=1;
        Handle session=api.create();
        if (!session) {
            c->error=error();
            event(log,"session_error",(S32)c->error);
            failed=1;
            break;
        }
        c->session=1;
        c->requirements=api.requirements(session,criteria,sizeof(criteria));
        event(log,"requirements",(S32)c->requirements);
        if (!c->requirements) {
            Handle candidate=0;
            c->result=api.first(session,names[i],0,&candidate);
            c->found=!c->result && candidate && candidate!=BAD;
            event(log,"candidate_result",(S32)c->result);
            event(log,"candidate_handle_present",(S32)c->found);
        }
        /* Never acquire the session's candidate. Dispose of this entire session. */
        c->close=api.close(session);
        event(log,"session_close",(S32)c->close);
        if (c->close || c->requirements) { failed=1; break; }
    }
    api.deinit();
    return failed;
}

U32 check_host(Log log, Host *out) {
    static const U32 ids[]={0x21,0x302,0x28};
    if (started) return 1;
    started=1;
    U32 failed=0;
    for (U32 i=0; i<3; ++i) {
        CatalogRow *r=&out->directory[i];
        r->ipc_error=read_nodes(ids[i],0,r);
        event(log,"ipc_service",(S32)ids[i]);
        event(log,"lookup_error",(S32)r->ipc_error);
        if (r->ipc_error) failed=1;
        else {
            event(log,"count",(S32)r->count);
            if (r->count) {
                event(log,"major",(S32)r->ipc_major);
                event(log,"node",(S32)r->node);
            } else if (!i) failed=1;
        }
    }
    notifications(out);
    event(log,"ipc_handle_error",(S32)out->open_error);
    if (out->open_error) failed=1;
    for (U32 i=0; i<2; ++i) {
        Notification *n=&out->wait[i];
        event(log,"wait_index",(S32)i);
        event(log,"issued",(S32)n->issued);
        event(log,"aborted",(S32)n->aborted);
        event(log,"wait_error",(S32)n->error);
        if (!n->issued || n->error) failed=1;
    }
    return failed | candidates(log,out);
}
