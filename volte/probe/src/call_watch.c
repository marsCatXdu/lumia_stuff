/* Passive observation of a call placed separately in the system Phone app.
 * One VOICE client. The sole request is an empty Get All Call Info.
 * No dial, end, indication registration, IMS, data or profile operation. */
#include "call_watch.h"
#include "platform.h"

enum { LIMIT=192, INTERVAL=500, DURATION=45000 };
static const Service voice={4,2,9,MAX_REPLY,{0}};
static Byte reply[MAX_REPLY];
#define READ(x) __atomic_load_n(&(x),__ATOMIC_ACQUIRE)
#define WRITE(x,v) __atomic_store_n(&(x),(v),__ATOMIC_RELEASE)
#define NEXT(x) __atomic_fetch_add(&(x),1u,__ATOMIC_ACQ_REL)

typedef struct {
    U32 valid,ambiguous,ignore,id,state,type,mode,reason;
} Row;
/* The callback never waits on a lock, touches a worker stack, holds the
 * modem's buffer or writes a report. This storage outlives the client. */
static struct {
    void *client;
    U32 used,events,bad,end_seen;
    Row rows[LIMIT];
} capture;

static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }
static int array(const Byte *p,U32 n,U32 width) {
    if (!n || p[0]>7 || n!=1+width*p[0]) return 0;
    for (U32 i=0;i<p[0];++i)
        for (U32 k=0;k<i;++k)
            if (p[1+width*i]==p[1+width*k]) return 0;
    return 1;
}

/* The count, direction, state, type, mode and optional matched reason
 * are sufficient. Do not decode other optional arrays (including numbers).
 * A GET can omit the array. This is distinct from an explicit empty list. */
static int decode(const Byte *p,U32 size,int ind,Outcome *o) {
    const Byte *list=0,*reasons=0;
    U32 result=UNKNOWN,error=0;
    o->state=MALFORMED;
    if (!p || !size || size>MAX_REPLY) return 0;
    while (size) {
        if (size<3) return 0;
        U32 tag=*p,len=le16(p+1);
        if (len>size-3) return 0;
        size-=len+3; p+=3;
        if (tag==2) {
            if (ind || len!=4 || result!=UNKNOWN) return 0;
            result=le16(p); error=le16(p+2);
        } else if (tag==(ind ? 1u : 0x10u)) {
            if (list || !array(p,len,7)) return 0;
            list=p;
        } else if (tag==(ind ? 0x14u : 0x18u)) {
            if (reasons || !array(p,len,3)) return 0;
            reasons=p;
        }
        p+=len;
    }
    if (!ind && result==1 && error) {
        o->state=REJECTED; o->code=(S32)error; return 0;
    }
    if (!ind && (result || error)) return 0;
    if (!list) {
        if (!ind) o->state=ACCEPTED;
        return 0;
    }
    for (U32 i=0;i<*list;++i) {
        const Byte *q=list+1+7*i;
        if (!q[1] || q[1]>10 || q[2]==1 || q[2]>11 || !q[3] ||
            q[3]>2 || q[4]>7 || q[5]>1 || q[6]>1) return 0;
    }
    o->state=ACCEPTED;
    if (!*list) return 1;
    U32 slot=NEXT(capture.used);
    if (slot>=LIMIT) return 1;
    Row *r=capture.rows+slot;
    const Byte *q=list+1;
    r->ambiguous=*list!=1 || q[5];
    r->ignore=q[3]!=1 || (q[2]!=0 && q[2]!=2);
    if (!r->ambiguous && !r->ignore) {
        r->id=q[0]; r->state=q[1]; r->type=q[2]; r->mode=q[4];
        r->reason=UNKNOWN;
        if (reasons && (r->state==8 || r->state==9))
            for (U32 i=0;i<*reasons;++i)
                if (reasons[1+3*i]==r->id) r->reason=le16(reasons+2+3*i);
        if (r->state==9) WRITE(capture.end_seen,1);
    }
    WRITE(r->valid,1);
    return 1;
}

static void on_call(void *handle,U32 msg,void *data,U32 size,void *ctx) {
    if (ctx!=&capture || !handle || handle!=READ(capture.client) || msg!=0x2e) return;
    Outcome o={0};
    if (!decode(data,size,1,&o)) NEXT(capture.bad);
    else NEXT(capture.events);
}

static U32 rank(U32 state) {
    if (state==3) return 5;
    if (state==5) return 4;
    if (state==1 || state==4) return 3;
    return state==UNKNOWN ? 0 : 1;
}

static void summarize(CallWatch *w) {
    U32 id=UNKNOWN,n=READ(capture.used);
    w->events=READ(capture.events);
    w->bad+=READ(capture.bad);
    if (n>LIMIT) { w->mixed=1; n=LIMIT; }
    for (U32 i=0;i<n;++i) {
        Row *r=capture.rows+i;
        if (!READ(r->valid) || r->ambiguous) { w->mixed=1; continue; }
        if (r->ignore) { w->other=1; continue; }
        if (id==UNKNOWN) id=r->id;
        if (r->id!=id) { w->mixed=1; continue; }
        w->seen=1;
        U32 ip=r->type==2 && r->mode==4;
        if (rank(r->state)>rank(w->best_state) ||
            (ip && r->state==3 && !w->connected)) {
            w->best_state=r->state; w->best_type=r->type; w->best_mode=r->mode;
        }
        w->setup|=r->state==1 || r->state==4;
        w->alert|=r->state==5;
        w->ended|=r->state==9;
        w->ip_lte|=ip;
        if (r->state==3) {
            w->talk=1;
            w->connected|=ip;
            w->legacy|=r->type==0 && (r->mode==2 || r->mode==3);
        }
        if (r->reason!=UNKNOWN) {
            if (w->reason!=UNKNOWN && w->reason!=r->reason) w->mixed=1;
            w->reason=r->reason;
        }
        r->id=0;
    }
    if (w->other && w->seen) w->mixed=1;
    if (w->mixed) {
        w->reason=w->best_mode=w->best_type=w->best_state=UNKNOWN;
        w->connected=w->legacy=w->ip_lte=w->talk=w->setup=w->alert=w->ended=0;
    }
}

static void *open_voice(const Client *api) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,total=0;
    if (api->list(&voice,ep,&n,&total) || !n || n>MAX_ENDPOINTS || n!=total) return 0;
    const Endpoint *target=0;
    for (U32 i=0;i<n;++i) {
        const Endpoint *e=ep+i;
        if (!e->transport || (e->transport!=1 && e->instance!=16)) continue;
        if (target || e->version!=2 || e->transport!=1 || e->instance!=16) return 0;
        target=e;
    }
    void *h=0;
    if (!target || api->open(target,&voice,on_call,&capture,0,&h)) return 0;
    return h;
}

U32 watch_call(const Client *api,Log log,CallWatch *w) {
    w->reason=w->best_type=w->best_state=w->best_mode=w->release=UNKNOWN;
    void *h=open_voice(api);
    if (!h) return 1;
    WRITE(capture.client,h);
    U32 began=GetTickCount(),last=began,drain=0,failures=0;
    for (U32 i=0;i<=DURATION/INTERVAL;++i) {
        U32 now=GetTickCount();
        if (now-last>w->gap) w->gap=now-last;
        last=now;
        if (now-began>=DURATION) break;
        Byte empty=0;
        Outcome o={0};
        o.code=api->request(h,0x2f,&empty,0,reply,MAX_REPLY,&o.bytes,1000);
        ++w->polls;
        if (o.code) o.state=TRANSPORT;
        else if (decode(reply,o.bytes,0,&o)) ++w->lists;
        else if (o.state==ACCEPTED) ++w->missing;
        U32 used=o.code || o.bytes>MAX_REPLY ? MAX_REPLY : o.bytes;
        for (U32 k=0;k<used;++k) ((volatile Byte *)reply)[k]=0;
        if (!i) w->first=o;
        if (o.state!=ACCEPTED) { ++w->bad; ++failures; }
        else failures=0;
        if (failures>=3 || (!i && failures)) break;
        if (!i) WRITE(w->ready,1);
        if (READ(capture.end_seen) && ++drain>=3) break;
        if (READ(w->finish) || GetTickCount()-began>=DURATION) break;
        Sleep(INTERVAL);
    }
    WRITE(capture.client,0);
    w->release=(U32)api->release(h);
    w->elapsed=GetTickCount()-began;
    summarize(w);
    event(log,"lists",(S32)w->lists);
    event(log,"events",(S32)w->events);
    event(log,"max_gap_ms",(S32)w->gap);
    event(log,"release",(S32)w->release);
    if (w->release) return 4;
    if (w->mixed || w->other) return 5;
    if (!w->lists && !w->events) return 1;
    if (w->connected) return 0;
    return w->seen ? 3 : 2;
}
