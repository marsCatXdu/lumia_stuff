/* RM-892 foreground test of a single 3GPP2 profile. No network Start,
 * Stop, Modify, client binding or Windows activation is linked here.
 * Request a nonpersistent entry with a disposable APN distinct from its
 * optional PDN label. Keep the APN as the mandatory ownership marker. */
#include "platform.h"
#include "wds_slots.h"

static const Service nas={4,1,3,MAX_REPLY,{0}},voice={4,2,9,MAX_REPLY,{0}};
static const Service wds={4,1,1,MAX_REPLY,{0}};
enum { HOME,IDLE,SYSTEM,GPP,OTHER,CREATE,VERIFY,DROP };
enum { MARK=13, APN_LEN=MARK+8 };
static Byte buffer[MAX_REPLY];
typedef struct {
    const Client *api;
    Log log;
    Secondary *s;
    void *client;
    WindowsLinks win;
    Slots original;
    U32 slot,token,pdn,label;
    Byte apn[APN_LEN],name[MARK];
} Trial;

static void zero(void *ptr,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)ptr)[i]=0;
}
static U32 le16(const Byte *p) { return p[0] | (U32)p[1]<<8; }
static U32 le32(const Byte *p) { return le16(p) | le16(p+2)<<16; }
static int equal(const Byte *a,const Byte *b,U32 n) {
    for (U32 k=0;k<n;++k) if (a[k]!=b[k]) return 0;
    return 1;
}
static int member(const Slots *s,U32 i) {
    return i<255 && (s->bits[i>>5]&(1u<<(i&31)))!=0;
}

/* Count entries, including inactive ones. Never equate a multi-row reply
 * with lack of LTE. Refuse any active 3GPP2 technology in either view. */
static int rows(DataRows *r,const Byte *p,U32 n) {
    if (n<2 || *p>1 || p[1]>16 || n!=2u+9u*p[1]) return 0;
    r->count=p[1];
    for (U32 i=0;i<p[1];++i) {
        const Byte *row=p+2+9*i;
        U32 rat=le32(row+1);
        if (*row>1) return 0;
        if (!rat || rat==0x8000) continue;
        if (*row) ++r->other;
        else if (rat&0x20) ++r->lte;
    }
    return 1;
}

static int decode(Trial *t,U32 op,U32 size,Slots *list,DataRows *r) {
    Outcome *o=&t->s->last;
    U32 seen[8]={0},res=UNKNOWN,err=0,have=0,home=0,id=UNKNOWN;
    o->state=MALFORMED;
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
            res=le16(p); err=le16(p+2);
        } else if (op==HOME && tag==1) {
            if (n<5 || n!=5u+p[4]) return 0;
            if (p[0]==1 && p[2]==1)
                for (U32 j=5;j<n;++j) if (p[j]==8) have=1;
        } else if (op==HOME && tag==16) home=n==1 && *p==1;
        else if (op==IDLE && tag==16) have=n==1 && !*p;
        else if (op==SYSTEM && tag==16) {
            if (!rows(r,p,n)) return 0;
            have=1;
        } else if ((op==GPP || op==OTHER) && tag==1) {
            if (!parse_list(list,p,n,op==OTHER)) return 0;
            have=1;
        } else if (op==CREATE && tag==1) {
            if (n!=2 || p[0]!=1 || !p[1] || p[1]==255) return 0;
            id=p[1];
        } else if ((op==CREATE || op==DROP) && tag==0xe0) {
            if (n!=2) return 0;
            o->has_detail=1; o->detail=le16(p);
        } else if (op==VERIFY) {
            if (tag==0xa1) t->token=n==APN_LEN && equal(p,t->apn,n);
            if (tag==0xa2) t->pdn=n==1 && !*p;
            if (tag==0xb0) t->label=n==MARK && equal(p,t->name,n);
        }
    }
    if (res==1 && err && id==UNKNOWN) {
        o->state=REJECTED; o->code=(S32)err; return 0;
    }
    if (res || err || o->has_detail) return 0;
    if (op==CREATE) {
        if (id==UNKNOWN || member(&t->original,id)) return 0;
        t->slot=id;
    }
    if ((op==GPP || op==OTHER || op==SYSTEM) && !have) return 0;
    if (op==SYSTEM) r->valid=1;
    o->state=ACCEPTED;
    if (op==HOME) return have && home;
    if (op==IDLE) return have;
    return 1;
}

static int request(Trial *t,void *h,U32 op,Slots *list,DataRows *r) {
    Outcome *o=&t->s->last;
    zero(o,sizeof(*o));
    if (list) zero(list,sizeof(*list));
    U32 msg=0,len=0,size=0;
    Byte data[4+4+3+APN_LEN+4+3+MARK];
    zero(data,sizeof(data));
    switch (op) {
    case HOME: msg=0x24; break;
    case IDLE: msg=0x2f; break;
    case SYSTEM: msg=0x6b; break;
    case GPP: case OTHER:
        msg=0x2a; data[0]=16; data[1]=1; data[3]=op==OTHER; len=4;
        break;
    case CREATE:
        if (h!=t->client || t->slot || t->s->create.state || t->original.count!=12)
            return 0;
        msg=0x27;
        data[0]=1; data[1]=1; data[3]=1;            /* 3GPP2 */
        data[4]=0x8f; data[5]=1;                   /* request nonpersistence */
        data[8]=0xa1; data[9]=APN_LEN;
        for (U32 i=0;i<APN_LEN;++i) data[11+i]=t->apn[i];
        len=11+APN_LEN;
        data[len]=0xa2; data[len+1]=1; len+=4;     /* IPv4, value 0 */
        data[len]=0xb0; data[len+1]=MARK;
        for (U32 i=0;i<MARK;++i) data[len+3+i]=t->name[i];
        len+=3+MARK;
        t->s->uncertain=1;
        break;
    case VERIFY: case DROP:
        if (h!=t->client || !t->slot || t->slot>=255 ||
            member(&t->original,t->slot) || t->s->create.state!=ACCEPTED) return 0;
        if (op==VERIFY) t->token=t->label=t->pdn=0;
        else if (!t->token || t->s->owned!=2 || t->s->unique!=1 || t->s->drop.state)
            return 0;
        msg=op==VERIFY ? 0x2b : 0x29;
        data[0]=1; data[1]=2; data[3]=1; data[4]=(Byte)t->slot; len=5;
        break;
    default: return 0;
    }
    S32 rc=t->api->request(h,msg,data,len,buffer,sizeof(buffer),&size,
                           op==CREATE || op==DROP ? 5000 : 1500);
    int ok=0;
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else ok=decode(t,op,size,list,r);
    zero(buffer,sizeof(buffer)); zero(data,sizeof(data));
    event(t->log,"op",(S32)op);
    event(t->log,"state",o->state);
    return ok;
}

static void *open_client(Trial *t,const Service *svc,U32 k) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0;
    if (t->api->list(svc,ep,&n,&found) || !n || n>MAX_ENDPOINTS || n!=found)
        return 0;
    const Endpoint *target=0;
    for (U32 i=0;i<n;++i) {
        if (!ep[i].transport) continue;
        if (ep[i].instance!=16+k && ep[i].transport!=1+k) continue;
        if (target || ep[i].instance!=16+k || ep[i].transport!=1+k ||
            ep[i].version!=svc->major) return 0;
        target=ep+i;
    }
    void *h=0;
    if (!target || t->api->open(target,svc,0,0,0,&h) || !h) return 0;
    ++t->s->opened;
    return h;
}
static int release(Trial *t,void *h) {
    S32 rc=t->api->release(h);
    event(t->log,"release",rc);
    if (!rc) ++t->s->closed;
    return !rc;
}
static int control(Trial *t,U32 op) {
    void *h=open_client(t,op==HOME ? &nas : &voice,0);
    if (!h) return 0;
    int ok=request(t,h,op,0,0);
    return release(t,h) && ok;
}
static int baseline(Trial *t) {
    Links links;
    zero(&links,sizeof(links));
    int rc=read_links(t->api,t->log,&links);
    t->s->opened+=links.opened;
    t->s->closed+=links.opened-(links.release_fail!=0);
    if (rc || links.matched!=4 || links.opened!=4 || links.release_fail) return 0;
    for (U32 i=0;i<4;++i) {
        const Link *l=links.channel+i;
        if (l->result[0].state!=ACCEPTED || l->link!=(i==3 ? 2u : 1u)) return 0;
    }
    const Link *p=links.channel+3;
    return p->result[1].state==ACCEPTED && p->profile==1 && p->family==4 && !p->im;
}
static int route(Trial *t,int first) {
    WindowsLinks w;
    zero(&w,sizeof(w));
    if (read_windows_links(t->log,&w) || w.v4!=1 || w.v6 || !w.route_index ||
        !(w.route_low || w.route_high)) return 0;
    if (first) {
        t->win.route_index=w.route_index;
        t->win.route_low=w.route_low;
        t->win.route_high=w.route_high;
    }
    return w.route_index==t->win.route_index && w.route_low==t->win.route_low &&
           w.route_high==t->win.route_high;
}
static int same(const Slots *a,const Slots *b) {
    return a->count==b->count &&
           equal((const Byte *)a->bits,(const Byte *)b->bits,sizeof(a->bits));
}
static int inventory(Trial *t,void *h,U32 extra) {
    Slots now;
    if (!request(t,h,GPP,&now,0) || now.count!=5 || now.bits[0]!=0x3e ||
        !request(t,h,OTHER,&now,0)) return 0;
    if (extra) {
        if (!member(&now,extra) || member(&t->original,extra)) return 0;
        now.bits[extra>>5]&=~(1u<<(extra&31)); --now.count;
    }
    return same(&now,&t->original);
}
static int views(Trial *t,U32 extra,int network) {
    if (!inventory(t,t->client,extra)) return 0;
    void *h=open_client(t,&wds,3);
    if (!h) return 0;
    int ok=(!network || request(t,h,SYSTEM,0,t->s->sys+1)) && inventory(t,h,extra);
    return release(t,h) && ok;
}
static int verify(Trial *t) {
    if (!request(t,t->client,VERIFY,0,0) || !t->token) return 0;
    ++t->s->owned;
    t->s->label&=t->label;
    t->s->v4&=t->pdn;
    return 1;
}
static void run(Trial *t) {
    Secondary *s=t->s;
    s->gate=L"inventory";
    if (!request(t,t->client,SYSTEM,0,s->sys) ||
        !request(t,t->client,OTHER,&t->original,0) || t->original.count!=12 ||
        !views(t,0,1)) return;
    s->gate=L"active 3GPP2";
    if (s->sys[0].other || s->sys[1].other) return;
    s->gate=L"recheck";
    if (!control(t,HOME) || !control(t,IDLE) || !baseline(t) || !route(t,0) ||
        !inventory(t,t->client,0)) return;
    s->gate=L"OK";
    int created=request(t,t->client,CREATE,0,0);
    s->create=s->last;
    if (!created) {
        if (s->create.state==REJECTED && views(t,0,0)) {
            s->restored=1;
            s->uncertain=0;
        }
        return;
    }
    s->unique=views(t,t->slot,0);
    if (!s->unique || !verify(t)) return;
    if (!baseline(t) || !route(t,0) || !control(t,IDLE) ||
        !views(t,t->slot,0) || !verify(t)) return;
    int deleted=request(t,t->client,DROP,0,0);
    s->drop=s->last;
    if (deleted && views(t,0,0)) {
        s->restored=1;
        s->uncertain=0;
    }
}

U32 try_secondary(const Client *api,Log log,Secondary *s,U32 tick) {
    static U32 consumed;
    if (consumed) return 1;
    consumed=1;
    Trial t;
    zero(&t,sizeof(t));
    t.api=api; t.log=log; t.s=s;
    s->v4=s->label=s->restored=s->primary=s->route=UNKNOWN;
    for (U32 i=0;i<MARK;++i) {
        t.name[i]=i<5 ? "LQ30-"[i] : "0123456789abcdef"[(tick>>(4*(12-i)))&15];
        t.apn[i]=i<5 ? "lq30-"[i] : t.name[i];
    }
    for (U32 i=0;i<8;++i) t.apn[MARK+i]=".invalid"[i];
    s->gate=L"home LTE";
    if (!control(&t,HOME)) return 1;
    s->gate=L"call";
    if (!control(&t,IDLE)) return 1;
    s->gate=L"P1/links";
    if (!(s->primary=baseline(&t))) return 1;
    s->gate=L"route";
    if (!(s->route=route(&t,1))) return 1;
    s->gate=L"client";
    t.client=open_client(&t,&wds,0);
    if (!t.client) return 1;
    run(&t);
    release(&t,t.client);
    if (s->create.state!=SKIPPED) {
        s->primary=baseline(&t);
        s->route=route(&t,0);
    }
    zero(&t,sizeof(t));
    if (s->uncertain || s->opened!=s->closed || !s->primary || !s->route) return 4;
    if (s->create.state==REJECTED) return 2;
    if (s->create.state!=ACCEPTED) return 1;
    return s->label==1 && s->v4==1 && s->owned==2 ? 0 : 3;
}
