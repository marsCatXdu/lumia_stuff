/* Opt-in, foreground IPC name test. No host response path. The 0.18
 * client separately reads IMSA on a single IPC endpoint. */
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
typedef struct {
    Handle h;
    U32 name[2];
    Op ops[NOPS];
} Port;
#if STATUS_PROBE == 18
WIN U32 WaitForMultipleObjectsEx(U32,const Handle *,U32,U32,U32);
static Port media;
#endif
static Port data_port;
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

static U32 change(Port *p,U32 code,Watch *w) {
    Op *op=&p->ops[code==ADD ? PUBLISH : WITHDRAW];
    if (DeviceIoControl(p->h,code,p->name,sizeof(p->name),0,0,&op->bytes,&op->ov)) return 0;
    U32 e=error();
    if (e!=PENDING) return e;
    op->pending=1;
    return finish(p->h,op,500,w);
}

static U32 remaining(U32 start) {
    U32 elapsed=GetTickCount()-start;
    return elapsed<WINDOW ? WINDOW-elapsed : 0;
}

static U32 inspect(Port *p,U32 n,U32 start,Watch *w) {
    if (n<15 || n>sizeof(packet)) return INVALID;
    Op *op=&p->ops[READ];
    if (!ReadFile(p->h,packet,n,&op->bytes,&op->ov)) {
        U32 e=error();
        if (e!=PENDING) return e;
        op->pending=1;
        U32 left=remaining(start);
        e=finish(p->h,op,left<400 ? left : 400,w);
        if (e) return e;
    }
    /* IPC source (two words), then service QMI header. Do not decode TLVs.
     * Report a message number only for a framed node-zero request. */
    if (op->bytes!=n || packet[13]+256u*packet[14]!=n-15) return INVALID;
    w->peer0=(packet[0]|packet[1]|packet[2]|packet[3])==0;
    w->request=packet[8]==0;
    if (w->peer0 && w->request) {
        w->message=packet[11]+256u*packet[12];
        if (p->name[0]==DCM) w->activate=w->message==0x20;
    }
    return 0;
}

static void init_watch(Watch *w) {
    w->imsa=w->node=w->before=w->publish=w->during=w->local=UNKNOWN;
    w->wait=w->read=w->peer0=w->request=w->message=w->activate=UNKNOWN;
    w->withdraw=w->close=w->after=UNKNOWN;
}

static void log_watch(Log log,Watch *w) {
    /* Keep all file writes outside the advertisement window. */
#define LOG(field) event(log,#field,(S32)w->field)
    LOG(imsa); LOG(node); LOG(before); LOG(publish); LOG(during); LOG(local);
    LOG(wait); LOG(read); LOG(peer0); LOG(request); LOG(message); LOG(activate);
    LOG(withdraw); LOG(close); LOG(after); LOG(error);
#undef LOG
}

static int arm(Port *p,Watch *w,U32 sid) {
    p->name[0]=sid;
    p->name[1]=1;
    Handle h=p->h=CreateFileW(L"\\\\.\\IPC",0xc0000000u,3,0,3,0x40000000u,0);
    if (h==BAD) { note(w,error()); return 0; }
    Op *data=&p->ops[DATA];
    for (U32 i=0;i<NOPS;++i) {
        p->ops[i].ov.event=CreateEventW(0,1,0,0);
        if (!p->ops[i].ov.event) { note(w,error()); return 0; }
    }
    if (DeviceIoControl(h,DATA_READY,0,0,0,0,&data->bytes,&data->ov)) {
        note(w,INVALID); return 0;
    }
    U32 e=error();
    if (e!=PENDING) { note(w,e); return 0; }
    data->pending=1;
    return 1;
}

static void withdraw(Port *p,Watch *w) {
    if (w->publish==UNKNOWN) return;
    /* An ADD can fail after local insertion. Always try the matching REMOVE
     * on this same port. Never open a different port to perform cleanup. */
    w->withdraw=change(p,REMOVE,w);
    note(w,w->withdraw);
}

static void close_port(Port *p,Watch *w) {
    if (!p->h || p->h==BAD) return;
    Handle h=p->h;
    Op *data=&p->ops[DATA];
    if (data->pending && !data->cancelled) {
        U32 e=finish(h,data,0,w);
        if (e!=ABORTED) {
            if (!e) w->wait=WAIT_LATE;
            else note(w,e);
        }
    }
    w->close=CloseHandle(h) ? 0 : error();
    note(w,w->close);
    for (U32 i=0;i<NOPS;++i)
        if (p->ops[i].ov.event && !p->ops[i].pending && !CloseHandle(p->ops[i].ov.event))
            note(w,error());
}

static void clear_packet(void) {
    if (data_port.ops[READ].pending) return;
#if STATUS_PROBE == 18
    if (media.ops[READ].pending) return;
#endif
    for (U32 i=0;i<sizeof(packet);++i) ((volatile Byte *)packet)[i]=0;
}

#if STATUS_PROBE == 17
static void listen_once(Watch *w) {
    if (!lookup(w,0x21,&w->imsa,&w->node) || w->node!=0) return;
    lookup(w,DCM,&w->before,0);
    if (w->before!=0) return;
    Port *p=&data_port;
    if (!arm(p,w,DCM)) goto cleanup;
    Op *data=&p->ops[DATA];
    U32 e;
    lookup(w,DCM,&w->before,0);
    if (w->before!=0) goto cleanup;
    U32 start=GetTickCount();
    w->publish=change(p,ADD,w);
    note(w,w->publish);
    if (!w->error && lookup(w,DCM,&w->during,&w->local) && w->local==1) {
        e=finish(p->h,data,remaining(start),w);
        if (e==TIMEOUT) w->wait=WAIT_IDLE;
        else if (e) note(w,e);
        else if (!remaining(start)) w->wait=WAIT_LATE;
        else {
            w->wait=WAIT_PACKET;
            w->read=inspect(p,data->bytes,start,w);
            note(w,w->read);
        }
    }
cleanup:
    withdraw(p,w);
    close_port(p,w);
    clear_packet();
    if (w->publish!=UNKNOWN) lookup(w,DCM,&w->after,0);
}

U32 watch_dcm(Log log,Watch *w) {
    if (started) return 1;
    started=1;
    init_watch(w);
    listen_once(w);
    log_watch(log,w);
    return w->error || w->after!=0 || (w->wait!=WAIT_IDLE && w->wait!=WAIT_PACKET);
}
#else
enum { RTP=0x28, NO_PACKET=2 };
typedef struct {
    const Client *api;
    void *imsa;
    U32 start;
    Comparison *out;
} Trial;

static int baseline(const Snapshot *s) {
    for (U32 i=0;i<2;++i)
        if (s->result[i].state!=REJECTED || s->result[i].code!=3) return 0;
    return 1;
}

/* Stop on the first signaled port, even between two status reads. Never
 * interpret a message from an unpublished port as a modem request. */
static int quiet(Trial *t,U32 phase,U32 ms) {
    Comparison *c=t->out;
    Watch *d=&c->ports[0];
    Handle ev[2]={data_port.ops[DATA].ov.event,media.ops[DATA].ov.event};
    U32 left=remaining(t->start);
    U32 index=WaitForMultipleObjectsEx(2,ev,0,ms<left ? ms : left,0);
    if (index==TIMEOUT) return 1;
    if (index>1) { note(d,error()); return 0; }
    Watch *w=&c->ports[index];
    if (w->publish!=0) { note(w,INVALID); return 0; }
    Port *p=index ? &media : &data_port;
    Op *data=&p->ops[DATA];
    c->phase=phase;
    U32 e=finish(p->h,data,0,w);
    if (e) { note(w,e); return 0; }
    c->first=index;
    if (!remaining(t->start)) { w->wait=WAIT_LATE; return 0; }
    w->wait=WAIT_PACKET;
    w->read=inspect(p,data->bytes,t->start,w);
    note(w,w->read);
    return 0;
}

static int sample(Trial *t,U32 phase) {
    Snapshot *s=&t->out->samples[phase];
    for (U32 i=0;i<2;++i) {
        if (phase==DATA_ONLY || phase==BOTH) {
            if (!quiet(t,phase,0)) return 0;
            if (remaining(t->start)<1100) { note(t->out->ports,TIMEOUT); return 0; }
        }
        status_get(t->api,t->imsa,s,i);
        U32 state=s->result[i].state;
        if (state!=ACCEPTED && state!=REJECTED) return 0;
    }
    return 1;
}

static int absent(Watch *w,U32 sid) {
    lookup(w,sid,&w->before,0);
    return w->before==0;
}

static int active(Watch *w,U32 sid) {
    return lookup(w,sid,&w->during,&w->local) && w->local==1;
}

static int publish(Port *p,Watch *w) {
    w->publish=change(p,ADD,w);
    note(w,w->publish);
    return !w->error && active(w,p->name[0]);
}

static int trial(Trial *t) {
    Comparison *c=t->out;
    Watch *d=&c->ports[0],*r=&c->ports[1];
    int complete=0;
    if (!lookup(d,0x21,&d->imsa,&d->node) || d->node!=0 ||
        !absent(d,DCM) || !absent(r,RTP)) return 0;
    c->connect=open_imsa(t->api,&t->imsa);
    if (c->connect) return 0;
    c->opened=1;
    if (!sample(t,PRE) || !baseline(&c->samples[PRE])) goto done;
    /* Prepare both data waits and both removal records before publication. */
    if (!arm(&data_port,d,DCM) || !arm(&media,r,RTP)) goto done;
    if (!absent(d,DCM) || !absent(r,RTP)) goto done;
    t->start=GetTickCount();
    if (!publish(&data_port,d) || !quiet(t,DATA_ONLY,1000)) goto done;
    if (!active(d,DCM) || !absent(r,RTP) || !sample(t,DATA_ONLY)) goto done;
    if (!quiet(t,DATA_ONLY,0)) goto done;
    if (!baseline(&c->samples[DATA_ONLY])) { c->first=NO_PACKET; complete=1; goto done; }
    if (!active(d,DCM) || !absent(r,RTP) || !quiet(t,DATA_ONLY,0)) goto done;
    if (remaining(t->start)<4000) { note(d,TIMEOUT); goto done; }
    if (!publish(&media,r)) goto done;
    if (!quiet(t,BOTH,1500) || !active(d,DCM) || !active(r,RTP)) goto done;
    if (!sample(t,BOTH) || !quiet(t,BOTH,0)) goto done;
    if (baseline(&c->samples[BOTH]) && !quiet(t,BOTH,remaining(t->start))) goto done;
    c->first=NO_PACKET;
    complete=1;
done:
    withdraw(&media,r);
    withdraw(&data_port,d);
    close_port(&media,r);
    close_port(&data_port,d);
    clear_packet();
    if (c->first>=2 && ((d->publish==0 && d->wait==WAIT_LATE) ||
                        (r->publish==0 && r->wait==WAIT_LATE))) {
        c->first=d->wait==WAIT_LATE ? 0 : 1;
        c->phase=r->publish==UNKNOWN ? DATA_ONLY : BOTH;
        complete=0;
    }
    if (d->publish!=UNKNOWN) {
        lookup(d,DCM,&d->after,0);
        lookup(r,RTP,&r->after,0);
        c->unsafe=data_port.ops[PUBLISH].pending || media.ops[PUBLISH].pending ||
                  d->withdraw || d->close || d->after ||
                  (r->publish!=UNKNOWN && (r->withdraw || r->close || r->after));
        if (!c->unsafe && !r->after) {
            Sleep(500);
            if (!sample(t,POST)) complete=0;
        } else complete=0;
    }
    c->release=t->api->release(t->imsa);
    return complete && !d->error && !r->error && !c->release;
}

U32 compare_services(const Client *api,Log log,Comparison *c) {
    if (started) return 1;
    started=1;
    init_watch(c->ports);
    init_watch(c->ports+1);
    c->phase=c->first=UNKNOWN;
    for (U32 i=0;i<PHASES;++i) {
        Snapshot *s=&c->samples[i];
        s->registered=s->registration=s->voice=s->rat=UNKNOWN;
    }
    Trial t={api,0,0,c};
    int ok=trial(&t);
    log("DCM"); log_watch(log,c->ports);
    log("RTP"); log_watch(log,c->ports+1);
    event(log,"connect",c->connect);
    event(log,"opened",(S32)c->opened);
    event(log,"first_port",(S32)c->first);
    event(log,"first_phase",(S32)c->phase);
    for (U32 i=0;i<PHASES;++i) {
        const Snapshot *s=&c->samples[i];
        event(log,"phase",(S32)i);
        for (U32 j=0;j<2;++j) {
            event(log,"state",s->result[j].state);
            event(log,"code",s->result[j].code);
        }
        event(log,"registered",(S32)s->registered);
        event(log,"registration",(S32)s->registration);
        event(log,"voice",(S32)s->voice);
        event(log,"rat",(S32)s->rat);
    }
    event(log,"release",c->release);
    return !ok;
}
#endif
