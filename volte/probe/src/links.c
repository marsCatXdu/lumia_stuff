/* WDS Get Packet Service Status and Get Runtime Settings on the four
 * instance numbers used by the RM-892 miniport. No bind, start or stop. */
#include "platform.h"

static const Service wds={4,1,1,MAX_REPLY,{0}};
static Byte reply[MAX_REPLY];

static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }

#if STATUS_PROBE >= 23
/* WDS 0x2D tag 0x24. The RM-892 codec uses a byte count and a
 * little-endian 16-bit length per entry. Never copy the names. */
static int valid_names(const Byte *p,U32 n) {
    if (!n || *p>15) return 0;
    U32 pos=1;
    for (U32 j=0;j<*p;++j) {
        if (n-pos<2) return 0;
        U32 size=le16(p+pos);
        pos+=2;
        if (size>256 || size>n-pos) return 0;
        pos+=size;
    }
    return pos==n;
}
#endif

#if STATUS_PROBE >= 26
/* Reject obvious placeholders. Presence alone says nothing about routing. */
static int candidate4(const Byte *p) {
    U32 v=le16(p) | (le16(p+2)<<16);
    return v && v!=0xffffffffu;
}
#endif

static void decode(Link *r,U32 step,U32 size) {
#if STATUS_PROBE >= 23
    Proxies proxy={UNKNOWN,UNKNOWN,UNKNOWN,UNKNOWN};
#if STATUS_PROBE >= 24
    U32 apn=UNKNOWN,addr=UNKNOWN;
#if STATUS_PROBE >= 27
    U32 local4=0;
#endif
#endif
#endif
    Outcome *o=&r->result[step];
    U32 seen[8]={0}, result=UNKNOWN, error=0;
    U32 link=UNKNOWN, profile=UNKNOWN, family=UNKNOWN, im=UNKNOWN;
    o->state=MALFORMED;
    if (size>sizeof(reply)) return;
    for (U32 offset=0;offset<size;) {
        if (size-offset<3) return;
        U32 tag=reply[offset],n=le16(reply+offset+1),bit=1u<<(tag&31);
        offset+=3;
        if (n>size-offset || (seen[tag>>5]&bit)) return;
        seen[tag>>5]|=bit;
        const Byte *p=reply+offset;
        offset+=n;
        if (tag==2) {
            if (n!=4) return;
            result=le16(p); error=le16(p+2);
        } else if (!step && tag==1) {
            if (n!=1 || *p<1 || *p>4) return;
            link=*p;
#if STATUS_PROBE >= 24
        } else if (step && tag==0x14) {
            if (n>150) return;
            apn=n==3 && (p[0]|32)=='i' && (p[1]|32)=='m' && (p[2]|32)=='s';
#if STATUS_PROBE >= 26
        } else if (step && tag==0x1e) {
            if (n!=4) return;
            addr=candidate4(p);
#if STATUS_PROBE >= 27
            if (addr) local4=le16(p) | (le16(p+2)<<16);
#endif
        } else if (step && tag==0x25) {
            if (n!=17 || p[16]>128) return;
#else
        } else if (step && tag==0x25) {
            if (n!=17 || p[16]>128) return;
            U32 any=0;
            for (U32 k=0;k<16;++k) any|=p[k];
            addr=any!=0;
#endif
#endif
        } else if (step && tag==0x1f) {
            if (n!=2) return;
            /* Only 3GPP indices have the meaning used in probe 0.20. */
            if (!p[0] && p[1] && p[1]!=255) profile=p[1];
#if STATUS_PROBE >= 23
        } else if (step && tag==0x22) {
            if (n!=1 || *p>1) return;
            proxy.pco=*p;
        } else if (step && (tag==0x23 || tag==0x2e)) {
            U32 width=tag==0x23 ? 4 : 16;
            if (!n || *p>20 || n!=1+*p*width) return;
#if STATUS_PROBE >= 26
            if (tag==0x23) for (U32 i=0;i<*p;++i) {
                if (!candidate4(p+1+4*i)) return;
            }
#elif STATUS_PROBE >= 24
            /* An all-zero placeholder is not a proxy candidate. */
            if (tag==0x2e) for (U32 i=0;i<*p;++i) {
                U32 any=0;
                for (U32 k=0;k<16;++k) any|=p[1+16*i+k];
                if (!any) return;
            }
#endif
            if (tag==0x23) proxy.v4=*p;
            else proxy.v6=*p;
        } else if (step && tag==0x24) {
            if (!valid_names(p,n)) return;
            proxy.names=*p;
#endif
        } else if (step && tag==0x2b) {
            if (n!=1) return;
            if (*p==4 || *p==6) family=*p;
        } else if (step && tag==0x2c) {
            if (n!=1 || *p>1) return;
            im=*p;
        }
    }
    if (result==1 && error) {
        o->state=REJECTED; o->code=(S32)error;
        return;
    }
    if (result || error || (!step && link==UNKNOWN)) return;
    if (!step) r->link=link;
    else { r->profile=profile; r->family=family; r->im=im; }
#if STATUS_PROBE >= 23
    if (step) r->proxy=proxy;
#if STATUS_PROBE >= 24
    if (step) { r->apn_ims=apn; r->address=addr; }
#if STATUS_PROBE >= 27
    if (step) r->local4=local4;
#endif
#endif
#endif
    o->state=ACCEPTED;
}

static int read_one(const Client *api,void *h,Log log,Link *r,U32 step) {
#if STATUS_PROBE >= 23
    /* 0x19c01 adds P-CSCF via PCO, address lists and name list. */
    Byte selector[]={0x10,4,0,1,0x9c,1,0};
#else
    /* WDS 0x2D mask 0x18001. Profile ID, IP family and IM CN only. */
    Byte selector[]={0x10,4,0,1,0x80,1,0};
#endif
#if STATUS_PROBE >= 24
#if STATUS_PROBE >= 27
    /* Add only IPv4 address to the P1 control mask. */
    int compare=(step==2 || step==3);
    if (step==3) { selector[4]=0x9d; step=1; }
#endif
    /* Only the trial client requests APN equality. */
    if (step==2) { selector[3]=0x09; selector[4]=0x9d; step=1; }
#endif
    U32 size=0;
    Outcome *o=r->result+step;
    S32 rc=api->request(h,step ? 0x2d : 0x22,selector,step ? sizeof(selector) : 0,
                        reply,sizeof(reply),&size,1500);
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else decode(r,step,size);
#if STATUS_PROBE >= 27
    if (!compare) *(volatile U32 *)&r->local4=0;
#endif
    for (U32 k=0;k<sizeof(reply);++k) ((volatile Byte *)reply)[k]=0;
    event(log,"get",step ? 0x2d : 0x22);
    event(log,"state",o->state);
    if (o->state==REJECTED || o->state==TRANSPORT) event(log,"code",o->code);
    return o->state==ACCEPTED || o->state==REJECTED;
}

#if STATUS_PROBE >= 24
int session_link(const Client *api,void *h,Log log,Link *r,U32 runtime) {
    r->link=r->profile=r->family=r->im=r->apn_ims=r->address=UNKNOWN;
    r->proxy.pco=r->proxy.v4=r->proxy.v6=r->proxy.names=UNKNOWN;
    if (!read_one(api,h,log,r,0) || r->result[0].state!=ACCEPTED) return 0;
    if (runtime && r->link==2)
        return read_one(api,h,log,r,runtime) && r->result[1].state==ACCEPTED;
    return 1;
}
#endif

U32 read_links(const Client *api,Log log,Links *s) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0,where[MBB_COUNT]={0};
    s->lookup=api->list(&wds,ep,&n,&found);
    event(log,"lookup",s->lookup);
    if (s->lookup || !n || n>MAX_ENDPOINTS || n!=found) return 12;
    s->listed=n;
    for (U32 j=0;j<n;++j) {
        U32 i=(U32)ep[j].instance-FIRST_MBB;
#if STATUS_PROBE >= 22
        event(log,"transport",ep[j].transport);
        event(log,"version",ep[j].version);
        event(log,"candidate",ep[j].instance);
#if STATUS_PROBE >= 23
        /* Do not assign a role if a selected transport also appears
         * under a conflicting instance. IPC records have no QMUX slot. */
        if (ep[j].transport && ep[j].transport<=MBB_COUNT &&
            i!=ep[j].transport-1u) return 1;
#endif
        if (!ep[j].transport || i>=MBB_COUNT) continue;
        s->channel[i].transport=ep[j].transport;
        s->channel[i].version=ep[j].version;
#else
        if (ep[j].transport!=1 || i>=MBB_COUNT) continue;
        if (!s->channel[i].present) ++s->matched;
#endif
        ++s->channel[i].present;
        where[i]=j;
    }
#if STATUS_PROBE >= 22
    for (U32 i=0;i<MBB_COUNT;++i) {
        const Link *r=s->channel+i;
        if (r->present==1 && r->transport==i+1 && r->version==wds.major) ++s->matched;
    }
#endif
    int failed=0;
    for (U32 i=0;i<MBB_COUNT;++i) {
        Link *r=s->channel+i;
        event(log,"instance",(S32)(i+FIRST_MBB));
        event(log,"matches",(S32)r->present);
        if (r->present!=1) { failed=1; continue; }
#if STATUS_PROBE >= 22
        /* RM-892 QCCI indexes its transport array by the first byte.
         * Each QMUX slot has a different context. Keep the original
         * record intact and reject unexpected or ambiguous mappings. */
        if (r->transport!=i+1 || r->version!=wds.major) { failed=1; continue; }
#endif
        void *h=0;
        S32 rc=api->open(ep+where[i],&wds,0,0,0,&h);
        if (rc || !h) {
            r->open_error=rc ? rc : -1;
            event(log,"open_error",r->open_error);
            failed=1;
            continue;
        }
        ++s->opened;
        r->opened=1;
        r->link=r->profile=r->family=r->im=UNKNOWN;
#if STATUS_PROBE >= 23
        r->proxy.pco=r->proxy.v4=r->proxy.v6=r->proxy.names=UNKNOWN;
        int complete=read_one(api,h,log,r,0);
#if STATUS_PROBE == 34
        /* Read an APN only on a secondary link, for equality in memory. */
        if (complete && r->link==2) complete=read_one(api,h,log,r,i==3 ? 3 : 2);
#elif STATUS_PROBE >= 32
        /* Keep the connected interface address in memory for one local
         * comparison. Step 3 uses the already tested P1 selector. */
        if (complete && r->link==2) complete=read_one(api,h,log,r,3);
#else
        if (complete && r->link==2) complete=read_one(api,h,log,r,1);
#endif
#else
        int complete=read_one(api,h,log,r,0) && read_one(api,h,log,r,1);
#endif
        r->release=api->release(h);
        event(log,"release",r->release);
        if (r->link!=UNKNOWN) event(log,"status",(S32)r->link);
        if (r->result[1].state==ACCEPTED) {
            event(log,"profile",(S32)r->profile);
            event(log,"family",(S32)r->family);
            event(log,"im_cn",(S32)r->im);
#if STATUS_PROBE >= 23
            event(log,"pco",(S32)r->proxy.pco);
            event(log,"proxy4",(S32)r->proxy.v4);
            event(log,"proxy6",(S32)r->proxy.v6);
            event(log,"proxy_names",(S32)r->proxy.names);
#endif
        }
        if (r->release) { s->release_fail=i+FIRST_MBB; return 1; }
        if (!complete) return 1;
    }
    return failed;
}
