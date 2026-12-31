/* Fixed WDS Get Profile List and Get Profile Settings requests only.
 * 0.10 checks P1/P2. 0.20 reads only IDs from a validated 3GPP list.
 * No profile write, client binding, activation or IMS command. */
#include "platform.h"

static Byte reply[MAX_REPLY];
static U32 le16(const Byte *b) { return b[0] | ((U32)b[1] << 8); }

static void discard(void) {
    for (U32 i=0;i<sizeof(reply);++i) ((volatile Byte *)reply)[i]=0;
}

void init_profiles(Profiles *s) {
    s->listed[0]=s->listed[1]=UNKNOWN;
    for (U32 i=0;i<SLOT_LIMIT;++i) {
        Profile *p=&s->slot[i];
        p->pdp=p->pco=p->dhcp=p->im=p->disabled=UNKNOWN;
        p->apn=APN_MISSING;
    }
}

/* Skip the variable-length labels, retaining only numeric slot IDs.
 * Reject partial, duplicated or out-of-filter entries. */
static int membership(const Byte *p,U32 n,Profiles *s) {
    if (!n) return 0;
    U32 count=*p++, bits[8]={0};
    --n;
    for (U32 i=0;i<count;++i) {
        if (n<3 || p[0]!=0 || p[2]>50 || 3u+p[2]>n) return 0;
        U32 j=p[1]>>5, mask=1u<<(p[1]&31);
        if (bits[j]&mask) return 0;
        bits[j]|=mask;
        U32 skip=3u+p[2];
        p+=skip; n-=skip;
    }
    if (n) return 0;
    s->listed[0]=(bits[0]>>1)&1;
    s->listed[1]=(bits[0]>>2)&1;
#if STATUS_PROBE == 20
    /* Prioritize low indices regardless of list order. Do not address
     * zero or the driver's 0xff sentinel. Count all omissions. */
    s->total=count;
    for (U32 i=1;i<255 && s->selected<SLOT_LIMIT;++i)
        if (bits[i>>5] & (1u<<(i&31))) s->index[s->selected++]=i;
#endif
    return 1;
}

static U32 apn_class(const Byte *p,U32 n) {
    if (!n) return APN_EMPTY;
#if STATUS_PROBE == 20
    if (n==3 && (p[0]|32)=='a' && (p[1]|32)=='p' && (p[2]|32)=='n')
        return p[0]=='A' && p[1]=='P' && p[2]=='N' ? APN_LITERAL : APN_CASE;
#endif
    return n==3 && (p[0]|32)=='i' && (p[1]|32)=='m' && (p[2]|32)=='s'
           ? APN_IMS : APN_OTHER;
}

/* Parse into temporary values. A rejected or malformed response cannot
 * supply settings, even if it includes success-looking TLVs. */
static void parse(Profiles *s,U32 index,Outcome *o,U32 size) {
    U32 result=UNKNOWN, error=0, extended=UNKNOWN, seen[8]={0};
    U32 apn=APN_MISSING,pdp=UNKNOWN,pco=UNKNOWN,dhcp=UNKNOWN,im=UNKNOWN,off=UNKNOWN;
    const Byte *list=0;
    U32 length=0;
    o->state=MALFORMED;
    if (size>sizeof(reply)) return;
    for (U32 pos=0;pos<size;) {
        if (size-pos<3) return;
        U32 tag=reply[pos], n=le16(reply+pos+1);
        pos+=3;
        if (n>size-pos) return;
        const Byte *p=reply+pos;
        pos+=n;
        U32 mask=1u<<(tag&31);
        if (seen[tag>>5]&mask) return;
        seen[tag>>5]|=mask;
        if (tag==2) {
            if (n!=4) return;
            result=le16(p); error=le16(p+2);
        } else if (tag==0xe0) {
            if (n!=2) return;
            extended=le16(p);
        } else if (!index) {
            if (tag==1) { list=p; length=n; }
        } else if (tag==0x14) {
            if (n>150) return;
            apn=apn_class(p,n);
        } else if (tag==0x11 || tag==0x1f || tag==0x21 || tag==0x22 || tag==0x2f) {
            if (n!=1 || p[0]>(tag==0x11 ? 3u : 1u)) return;
            if (tag==0x11) pdp=*p;
            if (tag==0x1f) pco=*p;
            if (tag==0x21) dhcp=*p;
            if (tag==0x22) im=*p;
            if (tag==0x2f) off=*p;
        }
    }
    if (result==1 && error) {
        o->state=REJECTED; o->code=(S32)error;
        if (extended!=UNKNOWN) { o->has_detail=1; o->detail=extended; }
        return;
    }
    if (result || error || extended!=UNKNOWN) return;
    if (!index) {
        if (!list || !membership(list,length,s)) return;
    } else {
        Profile *p=&s->slot[index-1];
        p->apn=apn; p->pdp=pdp; p->pco=pco;
        p->dhcp=dhcp; p->im=im; p->disabled=off;
    }
    o->state=ACCEPTED;
}

static void read_one(const Client *api,void *h,Log log,Profiles *s,U32 index) {
    Byte list[]={0x10,1,0,0};
    U32 id=index;
#if STATUS_PROBE == 20
    if (index) id=s->index[index-1];
#endif
    Byte get[]={1,2,0,0,(Byte)id};
    Outcome *o=index ? &s->slot[index-1].result : &s->list;
    U32 n=0;
    S32 rc=api->request(h,index ? 0x2b : 0x2a,index ? get : list,
                       index ? sizeof(get) : sizeof(list),reply,sizeof(reply),&n,TIMEOUT_MS);
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else parse(s,index,o,n);
    discard();
    event(log,"index",(S32)id);
    event(log,"result",o->state);
    event(log,"code",o->code);
    if (o->has_detail) event(log,"extended",(S32)o->detail);
    if (index) {
        const Profile *p=&s->slot[index-1];
#if STATUS_PROBE == 10
        event(log,"listed",(S32)s->listed[index-1]);
#endif
        event(log,"apn_class",(S32)p->apn);
        event(log,"pdp",(S32)p->pdp);
        event(log,"pco",(S32)p->pco);
        event(log,"dhcp",(S32)p->dhcp);
        event(log,"im_cn",(S32)p->im);
        event(log,"disabled",(S32)p->disabled);
    }
}

static U32 batch(const Client *api,void *h,Log log,void *data) {
    Profiles *s=(Profiles *)data;
#if STATUS_PROBE == 20
    read_one(api,h,log,s,0);
    if (s->list.state!=ACCEPTED) return 1;
    event(log,"listed",(S32)s->total);
    event(log,"selected",(S32)s->selected);
    U32 partial=s->selected!=s->total;
    for (U32 j=1;j<=s->selected;++j) {
        read_one(api,h,log,s,j);
        const Outcome *o=&s->slot[j-1].result;
        if (o->state!=ACCEPTED) partial=1;
        if (o->state==TRANSPORT || o->state==MALFORMED) break;
    }
    return partial;
#else
    for (U32 j=0;j<=2;++j) read_one(api,h,log,s,j);
    return s->list.state!=ACCEPTED || s->slot[0].result.state!=ACCEPTED ||
           s->slot[1].result.state!=ACCEPTED;
#endif
}

U32 read_profiles(const Client *api,Log log,Profiles *s) {
    return read_wds(api,log,&s->channel,batch,s);
}
