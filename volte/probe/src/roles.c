/* 0.11 reads defaults, attach and two profiles. 0.12 reads only the
 * two profiles and compares Windows entries to those keys. */
#include "platform.h"

static Byte reply[MAX_REPLY];
static struct { U32 n; Byte b[150]; } keys[5];

static void wipe(void *p,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}

void erase_apns(void) { wipe(keys,sizeof(keys)); }

void init_roles(Roles *s) {
    erase_apns();
    s->profile=s->ota=UNKNOWN;
    for (U32 i=0;i<READ_COUNT;++i) s->reads[i].ip=UNKNOWN;
}

static Byte lower(Byte c) {
    return c>='A' && c<='Z' ? c+32 : c;
}

static int equals(const Byte *p,U32 n,const char *literal) {
    for (U32 i=0;i<n;++i)
        if (!literal[i] || lower(p[i])!=literal[i]) return 0;
    return !literal[n];
}

/* Hints only, never evidence of profile ownership. SG comparisons use
 * the three RM-937 templates. Match full names except the marked labels. */
static U32 classify(const Byte *p,U32 n) {
    if (equals(p,n,"ims")) return IMS_EXACT;
    if (n>4 && p[3]=='.' && equals(p,3,"ims")) return IMS_LABEL;
    if (equals(p,n,"mms") || (n>4 && p[3]=='.' && equals(p,3,"mms"))) return MMS_LABEL;
    if (equals(p,n,"shwap") || equals(p,n,"sunsurf")) return SG_DATA;
    if (equals(p,n,"shmms") || equals(p,n,"miworld")) return SG_MMS;
    if (equals(p,n,"e-ideas")) return SG_SHARED;
    if (equals(p,n,"stm-ut") || equals(p,n,"xcap") || equals(p,n,"shxcap")) return SG_UT;
#if STATUS_PROBE == 12
    if (equals(p,n,"sos") || equals(p,n,"emergency") ||
        (n>4 && p[3]=='.' && equals(p,3,"sos"))) return SOS_HINT;
    if (equals(p,n,"volte") || equals(p,n,"ims-olp") ||
        equals(p,n,"ntnvolte-srn") || equals(p,n,"mcnims")) return VOICE_HINT;
    if (equals(p,n,"internet") || equals(p,n,"data")) return DATA_HINT;
#endif
    return OTHER_HINT;
}

U32 match_apn(const Byte *p,U32 n,U32 *hint) {
    if (!p) return NO_APN;
    if (!n) return EMPTY_APN;
    if (n>sizeof(keys[0].b)) return UNUSABLE_APN;
    for (U32 i=0;i<n;++i)
        if (p[i]<0x21 || p[i]>0x7e) return UNUSABLE_APN;
    if (hint) *hint=classify(p,n);
    for (U32 k=0;k<5;++k) {
        if (!keys[k].n) {
#if STATUS_PROBE == 12
            /* Only the two WDS reads supply a hint pointer. Never retain
             * a new Windows name or add a key during enumeration. */
            if (!hint) return DIFFERENT_APN;
#endif
            keys[k].n=n;
            for (U32 i=0;i<n;++i) keys[k].b[i]=lower(p[i]);
            return k+1;
        }
        if (keys[k].n!=n) continue;
        U32 i=0;
        while (i<n && keys[k].b[i]==lower(p[i])) ++i;
        if (i==n) return k+1;
    }
    return UNUSABLE_APN;
}

static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }

/* Commit no APN group until the complete TLV sequence and result pass.
 * Get LTE Attach uses 0/1/2 for v4/v6/dual, unlike PDP type 0/1/2/3. */
static void parse(Roles *s,U32 index,U32 size) {
    ApnRead *r=&s->reads[index];
    Outcome *o=&r->result;
    U32 seen[8]={0}, result=UNKNOWN, error=0, ext=UNKNOWN;
    U32 ip=UNKNOWN, ota=UNKNOWN, id=UNKNOWN, length=0;
    const Byte *apn=0;
#if STATUS_PROBE == 12
    U32 label=NO_HINT;
#endif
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
            ext=le16(p);
        } else if (index==DEFAULT_ID) {
            if (tag==1) {
                if (n!=1) return;
                id=*p;
            }
        } else if (tag==(index==ATTACH ? 0x10u : 0x14u)) {
            if (n>150) return;
            apn=p; length=n;
#if STATUS_PROBE == 12
        } else if (index==SLOT2 && tag==0x10) {
            if (n>50) return;
            if (n) label=classify(p,n);
#endif
        } else if (tag==0x11) {
            if (n!=1 || *p>(index==ATTACH ? 2u : 3u)) return;
            ip=*p;
            if (index==ATTACH && ip) ++ip;
        } else if (index==ATTACH && tag==0x12) {
            if (n!=1 || *p>1) return;
            ota=*p;
        }
    }
    if (result==1 && error) {
        o->state=REJECTED; o->code=(S32)error;
        if (ext!=UNKNOWN) { o->has_detail=1; o->detail=ext; }
        return;
    }
    if (result || error || ext!=UNKNOWN) return;
    if (index==DEFAULT_ID) {
        if (id==UNKNOWN) return;
        s->profile=id;
    } else {
        if (index==ATTACH) s->ota=ota;
        r->ip=ip;
        r->group=match_apn(apn,length,&r->hint);
#if STATUS_PROBE == 12
        r->label=label;
#endif
    }
    o->state=ACCEPTED;
}

static U32 batch(const Client *api,void *h,Log log,void *data) {
    Roles *s=(Roles *)data;
    /* No runtime input can select another profile. */
    static const struct { U32 id,n; Byte value[5]; } plan[]={
        [SLOT1]={0x2b,5,{1,2,0,0,1}}, [SLOT2]={0x2b,5,{1,2,0,0,2}},
#if STATUS_PROBE == 11
        [DEFAULTS]={0x2c,4,{1,1,0,0}}, [ATTACH]={0x85,0,{0}},
        [DEFAULT_ID]={0x49,5,{1,2,0,0,0}}
#endif
    };
    U32 failed=0;
    for (U32 i=0;i<sizeof(plan)/sizeof(*plan);++i) {
        ApnRead *r=&s->reads[i];
        U32 size=0;
        Byte request[5];
        for (U32 j=0;j<5;++j) request[j]=plan[i].value[j];
        S32 rc=api->request(h,plan[i].id,request,plan[i].n,reply,sizeof(reply),&size,TIMEOUT_MS);
        if (rc) { r->result.state=TRANSPORT; r->result.code=rc; }
        else parse(s,i,size);
        wipe(reply,sizeof(reply));
        if (r->result.state!=ACCEPTED || r->group==UNUSABLE_APN) failed=1;
        event(log,"read",(S32)i);
        event(log,"state",r->result.state);
        event(log,"code",r->result.code);
        if (r->result.has_detail) event(log,"extended",(S32)r->result.detail);
        if (i!=DEFAULT_ID) {
            event(log,"group",(S32)r->group);
            event(log,"ip",(S32)r->ip);
            if (i==SLOT1 || i==SLOT2) event(log,"hint",(S32)r->hint);
        }
    }
#if STATUS_PROBE == 12
    event(log,"p2_name_class",(S32)s->reads[SLOT2].label);
#else
    event(log,"default_slot",(S32)s->profile);
    event(log,"ota",(S32)s->ota);
#endif
    return failed;
}

U32 read_roles(const Client *api,Log log,Roles *s) {
    return read_wds(api,log,&s->channel,batch,s);
}
