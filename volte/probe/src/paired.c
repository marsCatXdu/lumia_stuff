/* RM-892 foreground staging. Only typed Create and Delete on 1.16.
 * 0.34 delegates a single acquisition to Windows. No raw WDS Start,
 * Stop or Modify request is issued by the app. */
#include "platform.h"
#include "wds_slots.h"

enum { HOME, IDLE, SYSTEM, LIST, GET, CREATE, DROP, MARK=13 };
typedef struct {
    Slots before;
    Byte name[MARK];
    U32 slot,conflict;
} Profile;
typedef struct {
    const Client *api;
    Log log;
    Paired *s;
    WindowsLinks win;
    void *h[2];
    Profile profile[2];
    U32 pending;
#if STATUS_PROBE == 34
    U32 tick,primary_ip;
#endif
} Trial;
#include "profile_guard.h"

typedef struct {
    Slots list;
    DataRows rows;
    Outcome result;
    U32 id,apn,ims,exact,label,family,v4,disabled,pco,im,persistent;
} Reply;
static Byte buffer[MAX_REPLY];

static int field(const Profile *f,Reply *r,U32 kind,U32 tag,const Byte *p,U32 n) {
    if (tag==(kind ? 0xa1u : 0x14u)) {
        if (n>100) return 0;
        for (U32 i=0;i<n;++i) if (!p[i]) return 0;
        r->apn=1;
        r->ims=n==3 && (p[0]|32)=='i' && (p[1]|32)=='m' && (p[2]|32)=='s';
        r->exact=r->ims && p[0]=='i' && p[1]=='m' && p[2]=='s';
    } else if (tag==(kind ? 0xb0u : 0x10u))
        r->label=n==MARK && equal(p,f->name,MARK);
    else if (tag==(kind ? 0xa2u : 0x11u)) {
        if (n!=1 || *p>3) return 0;
        r->family=1; r->v4=!*p;
    } else if (tag==(kind ? 0xa9u : 0x2fu)) {
        if (n!=1 || *p>1) return 0;
        r->disabled=kind ? !*p : *p;
    } else if (tag==0x8f) r->persistent=n!=1 || *p;
    else if (!kind && tag==0x1f) r->pco=n==1 && *p==1;
    else if (!kind && tag==0x22) r->im=n==1 && *p==1;
    return 1;
}

static int decode(const Profile *f,Reply *r,U32 op,U32 kind,U32 size) {
    U32 seen[8]={0},result=UNKNOWN,err=0,ok=0,home=0;
    r->result.state=MALFORMED;
    if (size>MAX_REPLY) return 0;
    for (U32 at=0;at<size;) {
        if (size-at<3) return 0;
        U32 tag=buffer[at],n=le16(buffer+at+1),mask=1u<<(tag&31);
        at+=3;
        if (n>size-at || (seen[tag>>5]&mask)) return 0;
        seen[tag>>5]|=mask;
        const Byte *p=buffer+at;
        at+=n;
        if (tag==2) {
            if (n!=4) return 0;
            result=le16(p); err=le16(p+2);
        } else if (op==HOME && tag==1) {
            if (n<5 || n!=5u+p[4]) return 0;
            if (p[0]==1 && p[2]==1)
                for (U32 j=5;j<n;++j) if (p[j]==8) ok=1;
        } else if (op==HOME && tag==16) home=n==1 && *p==1;
        else if (op==IDLE && tag==16) ok=n==1 && !*p;
        else if (op==SYSTEM && tag==16) ok=rows(&r->rows,p,n);
        else if (op==LIST && tag==1) ok=parse_list(&r->list,p,n,kind);
        else if (op==GET) {
            if (!field(f,r,kind,tag,p,n)) return 0;
        } else if (op==CREATE && tag==1) {
            if (n!=2 || p[0]!=kind || !p[1] || p[1]==255) return 0;
            r->id=p[1];
        } else if ((op==CREATE || op==DROP) && tag==0xe0) {
            if (n!=2) return 0;
            r->result.has_detail=1; r->result.detail=le16(p);
        }
    }
    if (result==1 && err && !r->id) {
        r->result.state=REJECTED; r->result.code=(S32)err; return 0;
    }
    if (result || err || r->result.has_detail) return 0;
    if (op==CREATE && (!r->id || member(&f->before,r->id))) return 0;
    if (op<=LIST && (!ok || (op==HOME && !home))) return 0;
    r->result.state=ACCEPTED;
    return 1;
}

static U32 create_fields(Byte *dst,const Profile *f,U32 kind) {
    /* Type 0 as in 0.28. Type 1 as in 0.30 with the real APN.
     * 0x8F=0 requests nonpersistence on each. The two labels differ. */
    static const Byte a[]={1,1,0,0, 0x10,MARK,0};
    static const Byte tail[]={0x11,1,0,0, 0x14,3,0,'i','m','s',
        0x1f,1,0,1, 0x22,1,0,1, 0x8f,1,0,0};
    static const Byte b[]={1,1,0,1, 0x8f,1,0,0, 0xa1,3,0,'i','m','s',
        0xa2,1,0,0, 0xb0,MARK,0};
    U32 len=kind ? sizeof(b) : sizeof(a);
    for (U32 i=0;i<len;++i) dst[i]=kind ? b[i] : a[i];
    for (U32 i=0;i<MARK;++i) dst[len++]=f->name[i];
    if (!kind) for (U32 i=0;i<sizeof(tail);++i) dst[len++]=tail[i];
    return len;
}

static int send(Trial *t,void *h,U32 op,U32 kind,U32 id,Reply *r) {
    static const Byte messages[]={0x24,0x2f,0x6b,0x2a,0x2b,0x27,0x29};
    Byte data[48]={0};
    U32 len=0,size=0;
    zero(r,sizeof(*r));
    if (!h || op>DROP || kind>1) return 0;
    Profile *f=t->profile+kind;
    if (op==CREATE || op==DROP) {
        if (h!=t->h[0] || f->before.count!=(kind ? 12u : 5u)) return 0;
        if (op==CREATE) {
            if (t->s->create[kind].state || f->slot || t->pending!=kind) return 0;
            t->pending|=1u<<kind;
            len=create_fields(data,f,kind);
        } else if (t->s->drop[kind].state || t->s->create[kind].state!=ACCEPTED ||
                   !id || id!=f->slot || member(&f->before,id) || f->conflict ||
                   !(t->pending&(1u<<kind))) return 0;
    }
    if (op==LIST) {
        data[0]=16; data[1]=1; data[3]=(Byte)kind; len=4;
    } else if (op==GET || op==DROP) {
        if (id>=255) return 0;
        data[0]=1; data[1]=2; data[3]=(Byte)kind; data[4]=(Byte)id; len=5;
    }
    S32 rc=t->api->request(h,messages[op],data,len,buffer,sizeof(buffer),&size,
                           op==CREATE || op==DROP ? 5000 : 1500);
    int ok=0;
    if (rc) { r->result.state=TRANSPORT; r->result.code=rc; }
    else ok=decode(f,r,op,kind,size);
    zero(buffer,sizeof(buffer)); zero(data,sizeof(data));
    event(t->log,"op",(S32)op);
    event(t->log,"state",r->result.state);
    return ok;
}

static int control(Trial *t,U32 op) {
    void *h=open_client(t,op==HOME ? &nas : &voice,0);
    if (!h) return 0;
    Reply r;
    int ok=send(t,h,op,0,0,&r);
    return release(t,h) && ok;
}
static int idle(Trial *t) {
    return control(t,HOME) && control(t,IDLE) && baseline(t) && route(t,0);
}
static int radio(Trial *t) {
    for (U32 k=0;k<2;++k) {
        Reply r;
        if (!send(t,t->h[k],SYSTEM,0,0,&r) || r.rows.count!=2 ||
            r.rows.lte!=1 || r.rows.other) return 0;
    }
    return 1;
}

/* Compare exact typed index sets. Numeric overlap across families is valid. */
static int lists(Trial *t,U32 kind,U32 extra) {
    const Slots *before=&t->profile[kind].before;
    for (U32 k=0;k<2;++k) {
        Reply r;
        if (!send(t,t->h[k],LIST,kind,0,&r)) return 0;
        if (extra) {
            if (member(before,extra) || !member(&r.list,extra)) return 0;
            r.list.bits[extra>>5]&=~(1u<<(extra&31)); --r.list.count;
        }
        if (!same(&r.list,before)) return 0;
    }
    return 1;
}

static int snapshot(Trial *t) {
    for (U32 kind=0;kind<2;++kind) {
        Reply r;
        if (!send(t,t->h[0],LIST,kind,0,&r) ||
            r.list.count!=(kind ? 12u : 5u) || (!kind && r.list.bits[0]!=0x3e)) return 0;
        t->profile[kind].before.count=r.list.count;
        for (U32 j=0;j<8;++j) t->profile[kind].before.bits[j]=r.list.bits[j];
        if (!lists(t,kind,0)) return 0;
    }
    t->s->gate=L"existing APNs";
    for (U32 k=0;k<2;++k) for (U32 kind=0;kind<2;++kind) {
        const Profile *f=t->profile+kind;
        for (U32 i=0;i<255;++i) if (member(&f->before,i)) {
            Reply r;
            if (!send(t,t->h[k],GET,kind,i,&r) || !r.apn || !r.family ||
                r.ims || r.label) return 0;
            ++t->s->read[k];
        }
    }
    return 1;
}

static int create(Trial *t,U32 kind) {
    Reply r;
    int ok=send(t,t->h[0],CREATE,kind,0,&r);
    t->s->create[kind]=r.result;
    if (ok) t->profile[kind].slot=r.id;
    else if (r.result.state==REJECTED) t->pending&=~(1u<<kind);
    return ok;
}

/* A label and the exact APN on BOTH endpoints prove identity for this
 * test. Never infer ownership from the APN, numeric ID or list delta alone.
 * Check suitability separately so a wrong PDP type can still be removed. */
static int inspect(Trial *t,U32 kind,int measure) {
    Profile *f=t->profile+kind;
    if (!f->slot || f->conflict || !lists(t,kind,f->slot)) return 0;
    int good=1;
    for (U32 i=0;i<2;++i) {
        U32 k=1-i; /* Read the creating endpoint last before Delete. */
        Reply r;
        if (!send(t,t->h[k],GET,kind,f->slot,&r)) return 0;
        if (!r.label || !r.exact) { f->conflict=1; return 0; }
        int match=r.v4 && !r.disabled && !r.persistent && (kind || (r.pco && r.im));
        if (!match) good=0;
        if (measure) t->s->match[2*k+kind]=match;
    }
    return !measure || good;
}
static void remove_one(Trial *t,U32 kind) {
    Profile *f=t->profile+kind;
    if (!f->slot || f->conflict || !idle(t) || !inspect(t,kind,0)) return;
    Reply r;
    if (send(t,t->h[0],DROP,kind,f->slot,&r)) t->pending&=~(1u<<kind);
    t->s->drop[kind]=r.result;
}

static int stage(Trial *t) {
    Paired *s=t->s;
    s->gate=L"system";
    if (!radio(t)) return 0;
    s->gate=L"inventory";
    if (!snapshot(t)) return 0;
#if STATUS_PROBE == 34
    s->gate=L"CM pre";
    if (!managed_prepare(&s->cm,t->tick,t->log)) return 0;
#endif
    s->gate=L"recheck";
    if (!idle(t) || !radio(t) || !lists(t,0,0) || !lists(t,1,0)) return 0;
    s->gate=L"3GPP";
    if (!create(t,0) || !inspect(t,0,1)) return 0;
    s->gate=L"recheck A";
    if (!idle(t) || !radio(t) || !lists(t,1,0) || !inspect(t,0,1)) return 0;
    s->gate=L"3GPP2";
    if (!create(t,1)) return 0;
    s->gate=L"pair";
    for (U32 i=0;i<4;++i) s->match[i]=UNKNOWN;
    int a=inspect(t,0,1);
    int b=inspect(t,1,1);
    if (!a || !b || !radio(t) || !lists(t,0,t->profile[0].slot) ||
        !lists(t,1,t->profile[1].slot)) return 0;
    s->gate=L"OK";
    return 1;
}

#if STATUS_PROBE == 34
/* Inspect every channel. Windows chooses the adapter, so a fixed 1.16
 * assumption would miss a session. Only a unique, verified second IPv4
 * address is eligible for a local bind. */
static int observe(Trial *t) {
    Managed *s=&t->s->cm;
    for (U32 i=0;i<4;++i) {
        if (i) Sleep(1000);
        Links links;
        zero(&links,sizeof(links));
        U32 rc=read_links(t->api,t->log,&links);
        t->s->opened+=links.opened;
        t->s->closed+=links.opened-(links.release_fail!=0);
        ++s->samples;
        const Link *p=links.channel+3,*q=0;
        U32 count=0;
        for (U32 k=0;k<3;++k) {
            const Link *r=links.channel+k;
            if (r->result[0].state!=ACCEPTED || (r->link!=1 && r->link!=2)) rc=1;
            if (r->link==2) { q=r; ++count; s->channel=16+k; }
        }
        if (rc || links.matched!=4 || links.opened!=4 || links.release_fail ||
            count>1 || p->link!=2 || p->result[1].state!=ACCEPTED ||
            p->profile!=1 || p->family!=4 || p->local4!=t->primary_ip) {
            zero(&links,sizeof(links));
            return 0;
        }
        s->channel=count ? s->channel : UNKNOWN;
        s->profile=s->ims=s->v4=s->names=s->pco=s->im=UNKNOWN;
        WindowsLinks *w=&links.win;
        w->compare[0]=p->local4;
        if (q && q->result[1].state==ACCEPTED) {
            s->ims=q->apn_ims;
            s->profile=q->profile;
            s->v4=q->proxy.v4; s->names=q->proxy.names;
            s->pco=q->proxy.pco; s->im=q->im;
            if (q->apn_ims==1 && q->profile==t->profile[0].slot &&
                q->family==4 && q->local4 && q->local4!=p->local4)
                w->compare[1]=q->local4;
        }
        int valid=read_windows_links(t->log,w)==0 && w->v4==1 && !w->v6 &&
            w->route_index==t->win.route_index && w->route_low==t->win.route_low &&
            w->route_high==t->win.route_high && w->match[0]==1;
        s->windows=valid ? w->match[1] : UNKNOWN;
        if (valid && s->windows==2 && q) {
            s->bind=bind_secondary(q->local4);
            event(t->log,"secondary_bind",(S32)s->bind);
            zero(&links,sizeof(links));
            return s->bind==0;
        }
        zero(&links,sizeof(links));
        if (!valid) return 0;
    }
    return 0;
}
static int run_managed(Trial *t) {
    Paired *s=t->s;
    s->gate=L"select";
    if (!managed_select()) return 0;
    s->gate=L"recheck";
    if (!idle(t) || !radio(t) || !inspect(t,0,1) || !inspect(t,1,1)) return 0;
    s->gate=L"acquire";
    if (!managed_acquire()) return 0;
    s->gate=L"address";
    if (!observe(t)) return 0;
    s->gate=L"OK";
    return 1;
}
#endif

U32 try_pair(const Client *api,Log log,Paired *s,U32 tick) {
    static U32 consumed;
    if (consumed) return 1;
    consumed=1;
    Trial t;
    zero(&t,sizeof(t));
    t.api=api; t.log=log; t.s=s;
#if STATUS_PROBE == 34
    t.tick=tick;
    s->cm.pre=UNKNOWN;
#define PAIR_PREFIX(k) ((k) ? "LB34-" : "LA34-")
#else
#define PAIR_PREFIX(k) ((k) ? "LB31-" : "LA31-")
#endif
    s->primary=s->route=s->restored=UNKNOWN;
    for (U32 i=0;i<4;++i) s->match[i]=UNKNOWN;
    for (U32 k=0;k<2;++k) for (U32 i=0;i<MARK;++i)
        t.profile[k].name[i]=i<5 ? PAIR_PREFIX(k)[i] :
            "0123456789abcdef"[(tick>>(4*(12-i)))&15];
#undef PAIR_PREFIX
    s->gate=L"home LTE";
    if (!control(&t,HOME)) return 1;
    s->gate=L"call";
    if (!control(&t,IDLE)) return 1;
    s->gate=L"P1/links";
    if (!(s->primary=baseline(&t))) return 1;
    s->gate=L"route";
    if (!(s->route=route(&t,1))) return 1;
    s->gate=L"clients";
    t.h[0]=open_client(&t,&wds,0);
    if (!t.h[0]) return 1;
    t.h[1]=open_client(&t,&wds,3);
    int paired=t.h[1] && t.h[1]!=t.h[0] && stage(&t);
#if STATUS_PROBE == 34
    int success=paired && run_managed(&t);
    int cleaned=managed_finish();
    if (!cleaned) s->uncertain=1;
    if (paired && s->cm.acquire!=UNKNOWN) {
        /* Windows owns the link. Never force it down. Wait for the
         * original four-link pattern before considering any modem delete. */
        U32 tries=0;
        while (!baseline(&t) && ++tries<12) Sleep(1000);
        if (tries==12) s->uncertain=1;
    }
    if (s->create[0].state!=SKIPPED && !s->uncertain) {
#else
    if (s->create[0].state!=SKIPPED) {
#endif
        /* Separate cleanup decisions. A lost B reply cannot authorize
         * deleting B, nor does it prevent verifying and removing A. */
        remove_one(&t,1);
        remove_one(&t,0);
        int a=lists(&t,0,0);
        int b=lists(&t,1,0);
        s->restored=a && b;
        s->uncertain=t.pending || !s->restored;
    }
    if (t.h[1] && t.h[1]!=t.h[0]) release(&t,t.h[1]);
    release(&t,t.h[0]);
    if (s->create[0].state!=SKIPPED) {
        s->primary=baseline(&t);
        s->route=route(&t,0);
    }
    zero(&t,sizeof(t));
    if (s->uncertain || s->closed!=s->opened || !s->primary || !s->route) return 4;
    if (s->create[0].state==SKIPPED) return 1;
    if (s->create[0].state==REJECTED || s->create[1].state==REJECTED) return 2;
#if STATUS_PROBE == 34
    if (success) return 0;
    return paired && !s->cm.acquire ? 3 : 2;
#else
    return paired ? 0 : 3;
#endif
}
