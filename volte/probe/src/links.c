/* WDS Get Packet Service Status and Get Runtime Settings on the four
 * instance numbers used by the RM-892 miniport. No bind, start or stop. */
#include "platform.h"

static const Service wds={4,1,1,MAX_REPLY,{0}};
static Byte reply[MAX_REPLY];

static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }

static void decode(Link *r,U32 step,U32 size) {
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
        } else if (step && tag==0x1f) {
            if (n!=2) return;
            /* Only 3GPP indices have the meaning used in probe 0.20. */
            if (!p[0] && p[1] && p[1]!=255) profile=p[1];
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
    o->state=ACCEPTED;
}

static int read_one(const Client *api,void *h,Log log,Link *r,U32 step) {
    /* WDS 0x2D mask 0x18001. Profile ID, IP family and IM CN only. */
    Byte selector[]={0x10,4,0,1,0x80,1,0};
    U32 size=0;
    Outcome *o=r->result+step;
    S32 rc=api->request(h,step ? 0x2d : 0x22,selector,step ? sizeof(selector) : 0,
                        reply,sizeof(reply),&size,1500);
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else decode(r,step,size);
    for (U32 k=0;k<sizeof(reply);++k) ((volatile Byte *)reply)[k]=0;
    event(log,"get",step ? 0x2d : 0x22);
    event(log,"state",o->state);
    if (o->state==REJECTED || o->state==TRANSPORT) event(log,"code",o->code);
    return o->state==ACCEPTED || o->state==REJECTED;
}

U32 read_links(const Client *api,Log log,Links *s) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0,where[MBB_COUNT]={0};
    s->lookup=api->list(&wds,ep,&n,&found);
    event(log,"lookup",s->lookup);
    if (s->lookup || !n || n>MAX_ENDPOINTS || n!=found) return 12;
    s->listed=n;
    for (U32 j=0;j<n;++j) {
        U32 i=(U32)ep[j].instance-FIRST_MBB;
#if STATUS_PROBE == 22
        event(log,"transport",ep[j].transport);
        event(log,"version",ep[j].version);
        event(log,"candidate",ep[j].instance);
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
#if STATUS_PROBE == 22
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
#if STATUS_PROBE == 22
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
        int complete=read_one(api,h,log,r,0) && read_one(api,h,log,r,1);
        r->release=api->release(h);
        event(log,"release",r->release);
        if (r->link!=UNKNOWN) event(log,"status",(S32)r->link);
        if (r->result[1].state==ACCEPTED) {
            event(log,"profile",(S32)r->profile);
            event(log,"family",(S32)r->family);
            event(log,"im_cn",(S32)r->im);
        }
        if (r->release) { s->release_fail=i+FIRST_MBB; return 1; }
        if (!complete) return 1;
    }
    return failed;
}
