/* Opt-in, one-shot IMS DCM name advertisement. No QMI send or reply path. */
#include "platform.h"
#ifndef PHONE_APP
#error This experiment requires an explicit choice in the phone UI
#endif

typedef struct {
    U32 internal, transferred, offset, high;
    Handle event;
} Overlapped;
_Static_assert(sizeof(Overlapped)==20, "WP8.1 ARM OVERLAPPED");
WIN U32 CancelIoEx(Handle, Overlapped *);
WIN U32 GetOverlappedResult(Handle, Overlapped *, U32 *, U32);
WIN Handle CreateEventW(void *, U32, U32, const Wide *);
WIN U32 ReadFile(Handle, void *, U32, U32 *, Overlapped *);

enum { DCM=0x302, DATA_READY=0x122017, ADD=0x12200c, REMOVE=0x122010 };
enum { INVALID=13, TIMEOUT=258, ABORTED=995, INCOMPLETE=996, PENDING=997, ABSENT=1168 };
enum { DATA, PUBLISH, READ, WITHDRAW, NOPS, WINDOW=8000 };
typedef struct {
    Overlapped ov;
    U32 bytes, pending, cancelled;
} Op;

/* One worker per process. Never reuse or drop storage for pending kernel I/O. */
static Op ops[NOPS];
static U32 name[2]={DCM,1};
static Byte packet[4096];
static U32 started;

static U32 error(void) {
    U32 e=GetLastError();
    return e ? e : INVALID;
}

static void note(Watch *w,U32 e) {
    if (e && !w->error) w->error=e;
}

static U32 lookup(Watch *w,U32 sid,U32 *count,U32 *node) {
    CatalogRow row={0};
    U32 e=read_nodes(sid,0,&row);
    *count=UNKNOWN;
    if (e) { note(w,e); return 0; }
    *count=row.count;
    if (node && row.count==1) *node=row.node;
    return row.count==1 && row.ipc_major==1;
}

/* Bound cancellation and settle a completion racing the timeout. A hung
 * operation keeps its event and storage until process teardown. */
static U32 finish(Handle h,Op *op,U32 ms,Watch *w) {
    U32 state=WaitForSingleObject(op->ov.event,ms);
    if (state) {
        if (state!=TIMEOUT) note(w,error());
        op->cancelled=1;
        if (!CancelIoEx(h,&op->ov)) {
            U32 e=error();
            if (e!=ABSENT) note(w,e);
        }
        WaitForSingleObject(op->ov.event,400);
    }
    U32 e=GetOverlappedResult(h,&op->ov,&op->bytes,0) ? 0 : error();
    if (e!=INCOMPLETE && e!=PENDING) op->pending=0;
    if (state==TIMEOUT && e==ABORTED && ms) return TIMEOUT;
    return e;
}

static U32 change(Handle h,U32 code,Watch *w) {
    Op *op=&ops[code==ADD ? PUBLISH : WITHDRAW];
    if (DeviceIoControl(h,code,name,sizeof(name),0,0,&op->bytes,&op->ov)) return 0;
    U32 e=error();
    if (e!=PENDING) return e;
    op->pending=1;
    return finish(h,op,500,w);
}

static U32 remaining(U32 start) {
    U32 elapsed=GetTickCount()-start;
    return elapsed<WINDOW ? WINDOW-elapsed : 0;
}

static U32 inspect(Handle h,U32 n,U32 start,Watch *w) {
    if (n<15 || n>sizeof(packet)) return INVALID;
    Op *op=&ops[READ];
    if (!ReadFile(h,packet,n,&op->bytes,&op->ov)) {
        U32 e=error();
        if (e!=PENDING) return e;
        op->pending=1;
        U32 left=remaining(start);
        e=finish(h,op,left<400 ? left : 400,w);
        if (e) return e;
    }
    /* IPC source (two words), then service QMI header. Do not decode TLVs.
     * Report a message number only for a framed node-zero request. */
    if (op->bytes!=n || packet[13]+256u*packet[14]!=n-15) return INVALID;
    w->peer0=(packet[0]|packet[1]|packet[2]|packet[3])==0;
    w->request=packet[8]==0;
    if (w->peer0 && w->request) {
        w->message=packet[11]+256u*packet[12];
        w->activate=w->message==0x20;
    }
    return 0;
}

static void listen_once(Watch *w) {
    if (!lookup(w,0x21,&w->imsa,&w->node) || w->node!=0) return;
    lookup(w,DCM,&w->before,0);
    if (w->before!=0) return;
    Handle h=CreateFileW(L"\\\\.\\IPC",0xc0000000u,3,0,3,0x40000000u,0);
    if (h==BAD) { note(w,error()); return; }
    Op *data=&ops[DATA];
    for (U32 i=0;i<NOPS;++i) {
        ops[i].ov.event=CreateEventW(0,1,0,0);
        if (!ops[i].ov.event) { note(w,error()); goto cleanup; }
    }
    if (DeviceIoControl(h,DATA_READY,0,0,0,0,&data->bytes,&data->ov)) {
        note(w,INVALID); goto cleanup;
    }
    U32 e=error();
    if (e!=PENDING) { note(w,e); goto cleanup; }
    data->pending=1;
    lookup(w,DCM,&w->before,0);
    if (w->before!=0) goto cleanup;
    U32 start=GetTickCount();
    w->publish=change(h,ADD,w);
    note(w,w->publish);
    if (!w->error && lookup(w,DCM,&w->during,&w->local) && w->local==1) {
        e=finish(h,data,remaining(start),w);
        if (e==TIMEOUT) w->wait=WAIT_IDLE;
        else if (e) note(w,e);
        else if (!remaining(start)) w->wait=WAIT_LATE;
        else {
            w->wait=WAIT_PACKET;
            w->read=inspect(h,data->bytes,start,w);
            note(w,w->read);
        }
    }
    /* An ADD can fail after local insertion. Always try the matching REMOVE
     * on this same port. Never open a different port to perform cleanup. */
    w->withdraw=change(h,REMOVE,w);
    note(w,w->withdraw);
cleanup:
    if (data->pending && !data->cancelled) {
        e=finish(h,data,0,w);
        if (e!=ABORTED) note(w,e);
    }
    w->close=CloseHandle(h) ? 0 : error();
    note(w,w->close);
    if (w->publish!=UNKNOWN) lookup(w,DCM,&w->after,0);
    for (U32 i=0;i<NOPS;++i)
        if (ops[i].ov.event && !ops[i].pending && !CloseHandle(ops[i].ov.event))
            note(w,error());
    if (!ops[READ].pending)
        for (U32 i=0;i<sizeof(packet);++i) ((volatile Byte *)packet)[i]=0;
}

U32 watch_dcm(Log log,Watch *w) {
    if (started) return 1;
    started=1;
    w->imsa=w->node=w->before=w->publish=w->during=w->local=UNKNOWN;
    w->wait=w->read=w->peer0=w->request=w->message=w->activate=UNKNOWN;
    w->withdraw=w->close=w->after=UNKNOWN;
    listen_once(w);
    /* Keep all file writes outside the advertisement window. */
#define LOG(field) event(log,#field,(S32)w->field)
    LOG(imsa); LOG(node); LOG(before); LOG(publish); LOG(during); LOG(local);
    LOG(wait); LOG(read); LOG(peer0); LOG(request); LOG(message); LOG(activate);
    LOG(withdraw); LOG(close); LOG(after); LOG(error);
#undef LOG
    return w->error || w->after!=0 || (w->wait!=WAIT_IDLE && w->wait!=WAIT_PACKET);
}
