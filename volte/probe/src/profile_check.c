/* RM-892 WDS GETs only. The device may return unrelated fields with a
 * profile. Decode only the selector fields and wipe the reply on every path.
 * No profile IDs, names, APNs or other returned strings go into the report. */
#include "platform.h"

enum { STATUS=0x22, LIST=0x2a, SETTINGS=0x2b, SYSTEM=0x6b, LIMIT=16 };
static const Service wds={4,1,1,MAX_REPLY,{0}};
static Byte buffer[MAX_REPLY];

typedef struct { U32 bits[8], count; } Slots;
typedef struct {
    Slots slots;
    U32 link, lte, name, family, enabled;
} Reply;

static U32 le16(const Byte *p) { return p[0] | (U32)p[1]<<8; }

/* The driver compares profile types and indices, including the technology
 * byte. Index 255 doubles as its no-match sentinel. Permit 3GPP2 index 0. */
static int parse_list(Slots *s,const Byte *p,U32 n,U32 kind) {
    if (!n) return 0;
    U32 at=1;
    for (U32 i=0;i<p[0];++i) {
        if (n-at<3 || p[at]!=kind) return 0;
        U32 id=p[at+1], len=p[at+2], mask=1u<<(id&31);
        if ((!kind && !id) || id==255 || len>50 || len>n-at-3) return 0;
        if (s->bits[id>>5]&mask) return 0;
        s->bits[id>>5]|=mask;
        at+=3+len;
    }
    s->count=*p;
    return at==n;
}

static void decode(Outcome *o,Reply *r,U32 msg,U32 kind,U32 size) {
    U32 seen[8]={0},result=UNKNOWN,error=0,have=0;
    o->state=MALFORMED;
    if (size>MAX_REPLY) return;
    for (U32 at=0;at<size;) {
        if (size-at<3) return;
        U32 tag=buffer[at], n=le16(buffer+at+1), bit=1u<<(tag&31);
        at+=3;
        if (n>size-at || (seen[tag>>5]&bit)) return;
        seen[tag>>5]|=bit;
        const Byte *p=buffer+at;
        at+=n;
        if (tag==2) {
            if (n!=4) return;
            result=le16(p); error=le16(p+2);
        } else if (msg==STATUS && tag==1) {
            if (n!=1 || !*p || *p>4) return;
            r->link=*p; have=1;
        } else if (msg==SYSTEM && tag==0x10) {
            /* Accept only a single 3GPP LTE entry as the replay's input.
             * Other valid arrays cannot establish the same driver branch. */
            if (n<2 || p[0]>1 || p[1]>16 || n!=2u+9u*p[1]) return;
            for (U32 i=0;i<p[1];++i) if (p[2+9*i]>1) return;
            r->lte=p[1]==1 && !p[0] && !p[2] && (p[3]&0x20)!=0;
            have=1;
        } else if (msg==LIST && tag==1) {
            if (!parse_list(&r->slots,p,n,kind)) return;
            have=1;
        } else if (msg==SETTINGS && tag==0xa1) {
            if (n>100) return;
            for (U32 i=0;i<n;++i) if (!p[i]) return;
            r->name=n==3 && p[0]=='i' && p[1]=='m' && p[2]=='s' ? 1 :
                    n==3 && p[0]=='A' && p[1]=='P' && p[2]=='N' ? 2 : 0;
        } else if (msg==SETTINGS && tag==0xa2) {
            if (n!=1 || *p>3) return;
            r->family=*p;
        } else if (msg==SETTINGS && tag==0xa9) {
            if (n!=1 || *p>1) return;
            r->enabled=*p;
        }
    }
    if (result==1 && error) {
        o->state=REJECTED; o->code=(S32)error;
        return;
    }
    if (result || error || (!have && msg!=SETTINGS)) return;
    o->state=ACCEPTED;
}

static int read_one(const Client *api,void *h,U32 msg,U32 kind,U32 id,
                    Outcome *o,Reply *r) {
    Byte data[5]={0};
    U32 length=0,size=0;
    switch (msg) {
    case LIST:
        data[0]=16; data[1]=1; data[3]=(Byte)kind; length=4;
        break;
    case SETTINGS:
        if (kind!=1 || id>=255) return 0;
        data[0]=1; data[1]=2; data[3]=1; data[4]=(Byte)id; length=5;
        break;
    case STATUS: case SYSTEM: break;
    default: return 0;
    }
    for (U32 i=0;i<8;++i) r->slots.bits[i]=0;
    r->slots.count=0;
    r->name=r->family=r->enabled=r->lte=r->link=UNKNOWN;
    S32 rc=api->request(h,msg,data,length,buffer,sizeof(buffer),&size,1500);
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else decode(o,r,msg,kind,size);
    for (U32 j=0;j<sizeof(buffer);++j) ((volatile Byte *)buffer)[j]=0;
    return o->state==ACCEPTED;
}

static int inspect(const Client *api,void *h,const Slots *ids,ProfileCheck *s) {
    if (ids->count>LIMIT) { s->capped=1; return 0; }
    for (U32 i=0;i<255;++i) {
        if (!(ids->bits[i>>5]&(1u<<(i&31)))) continue;
        Reply r;
        if (!read_one(api,h,SETTINGS,1,i,&s->first_error,&r)) return 0;
        ++s->read;
        if (r.name==UNKNOWN || r.family==UNKNOWN) ++s->missing;
        else if (r.name==1 && r.family==0) {
            /* The pinned selector accepts a missing enabled flag. */
            if (r.enabled==0) ++s->disabled;
            else ++s->matches;
        } else if (r.name==2 && r.family==2) ++s->placeholders;
    }
    return s->read==ids->count;
}

U32 check_profiles(const Client *api,Log log,ProfileCheck *s) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0,where[2]={UNKNOWN,UNKNOWN};
    Slots lists[2];
    int complete=1;
    S32 rc=api->list(&wds,ep,&n,&found);
    event(log,"lookup",rc);
    if (rc || !n || n>MAX_ENDPOINTS || n!=found) return 12;
    for (U32 j=0;j<n;++j) {
        if (!ep[j].transport) continue;
        if (ep[j].transport==1 || ep[j].transport==4 ||
            ep[j].instance==16 || ep[j].instance==19) {
            U32 k=ep[j].transport==4;
            if (ep[j].transport!=1+3*k || ep[j].instance!=16+3*k ||
                ep[j].version!=1 || where[k]!=UNKNOWN) return 12;
            where[k]=j;
        }
    }
    if (where[0]==UNKNOWN || where[1]==UNKNOWN) return 12;
    for (U32 k=0;k<2;++k) {
        WdsSide *side=k ? &s->primary : &s->control;
        void *h=0;
        rc=api->open(ep+where[k],&wds,0,0,0,&h);
        if (rc || !h) { event(log,"open",rc ? rc : -1); return 13; }
        ++s->opened;
        Reply r;
        if (read_one(api,h,STATUS,0,0,&side->status,&r)) side->link=r.link;
        else complete=0;
        if (read_one(api,h,SYSTEM,0,0,&side->system,&r)) side->lte=r.lte;
        else complete=0;
        if (!k) {
            if (read_one(api,h,LIST,0,0,&s->gpp,&r))
                s->baseline=r.slots.count==5 && r.slots.bits[0]==0x3e;
            else complete=0;
        }
        if (read_one(api,h,LIST,1,0,&side->list,&r)) {
            side->count=lists[k].count=r.slots.count;
            for (U32 i=0;i<8;++i) lists[k].bits[i]=r.slots.bits[i];
            if (!k && !inspect(api,h,lists,s)) complete=0;
        } else complete=0;
        rc=api->release(h);
        event(log,"release",rc);
        if (rc) { s->release_error=rc; return 1; }
        ++s->closed;
    }
    if (s->control.list.state==ACCEPTED && s->primary.list.state==ACCEPTED) {
        s->equal=1;
        for (U32 i=0;i<8;++i)
            if (lists[0].bits[i]!=lists[1].bits[i]) s->equal=0;
    }
    event(log,"read",(S32)s->read);
    event(log,"incomplete_fields",(S32)s->missing);
    event(log,"matches",(S32)s->matches);
    return !complete || !s->equal || s->missing;
}
