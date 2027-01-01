/* RM-892 fixed wire layouts for the foreground IMS PDN test.
 * No incoming handle, label, name, address or network identity is logged. */
#include "platform.h"

/* The temporary profile PDP type and the WDS client family have
 * different encodings. A missing PDP TLV must not validate as IPv4. */
#if STATUS_PROBE == 28
enum { TRIAL_PDP=0 }; /* 3GPP IPv4 */
#else
enum { TRIAL_PDP=3 }; /* 3GPP IPv4v6 */
#endif
static Byte buffer[MAX_REPLY];
static U32 get16(const Byte *p) { return p[0]+256u*p[1]; }
static U32 get32(const Byte *p) { return get16(p)+(get16(p+2)<<16); }
static int match(const Byte *a,const Byte *b,U32 n) {
    while (n--) if (*a++!=*b++) return 0;
    return 1;
}

/* Accept the observed profile set, or exactly that set plus our own
 * freshly assigned index. Skip labels, retaining no profile contents. */
static int inventory(const Byte *p,U32 n,U32 extra) {
    if (!n || *p!=(extra ? 6 : 5)) return 0;
    U32 bits=0,pos=1;
    for (U32 i=0;i<*p;++i) {
        if (n-pos<3 || p[pos] || p[pos+2]>50) return 0;
        U32 id=p[pos+1];
        if (extra && id==extra) id=6;
        else if (!id || id>5) return 0;
        if (bits&(1u<<id)) return 0;
        bits|=1u<<id;
        pos+=3u+p[pos+2];
        if (pos>n) return 0;
    }
    return pos==n && bits==(extra ? 126u : 62u);
}

#if STATUS_PROBE >= 25
/* WDS 0x6C response 0x10. Skip APN strings, including their contents.
 * Conservatively block on either family of any returned 3GPP entry.
 * A present empty list is distinguishable from a missing optional list. */
static int throttle(const Byte *p,U32 n,U32 *limited) {
    if (!n || p[0]>8) return 0;
    U32 pos=1,busy=0;
    for (U32 i=0;i<p[0];++i) {
        if (n-pos<11) return 0;
        const Byte *r=p+pos;
        if (r[0]>1 || r[1]>1 || r[10]>150 || r[10]>n-pos-11) return 0;
        if (r[0] || r[1] || get32(r+2) || get32(r+6)) busy=1;
        pos+=11u+r[10];
    }
    if (pos!=n) return 0;
    *limited=busy;
    return 1;
}
#endif

static void unpack(enum Operation op,const Ticket *t,Answer *a,U32 size) {
    U32 seen[8]={0},res=UNKNOWN,err=0,id=0,h=0,label=0,apn=0,pdp=0,pco=0,im=0;
    U32 home=0,lte=0,idle=0,list=0,reason=UNKNOWN,domain=UNKNOWN,detail=UNKNOWN;
    Outcome *o=&a->result;
    o->state=MALFORMED;
    if (size>MAX_REPLY) return;
    for (U32 pos=0;pos<size;) {
        if (size-pos<3) return;
        U32 tag=buffer[pos],n=get16(buffer+pos+1),mask=1u<<(tag&31);
        pos+=3;
        if ((seen[tag>>5]&mask) || n>size-pos) return;
        seen[tag>>5]|=mask;
        const Byte *p=buffer+pos;
        pos+=n;
        if (tag==2) {
            if (n!=4) return;
            res=get16(p); err=get16(p+2);
#if STATUS_PROBE >= 25
        } else if (op==THROTTLE && tag==0x10) {
            if (!throttle(p,n,&a->limited)) return;
#endif
        } else if (op==HOME && tag==1) {
            if (n<5 || n!=5u+p[4]) return;
            if (p[0]==1 && p[2]==1)
                for (U32 j=5;j<n;++j) if (p[j]==8) lte=1;
        } else if (op==HOME && tag==0x10) {
            home=n==1 && p[0]==1;
        } else if (op==IDLE && tag==0x10) {
            idle=n==1 && p[0]==0;
        } else if (op==INVENTORY && tag==1) {
            list=inventory(p,n,t->slot);
        } else if (op==CREATE_TEMP && tag==1) {
            if (n!=2 || p[0]!=0) return;
            id=p[1];
        } else if (op==VERIFY_TEMP) {
            if (tag==0x10) label=n==LABEL_SIZE && match(p,t->label,n);
            if (tag==0x11) pdp=n==1 && *p==TRIAL_PDP;
            if (tag==0x14) apn=n==3 && p[0]=='i' && p[1]=='m' && p[2]=='s';
            if (tag==0x1f) pco=n==1 && *p==1;
            if (tag==0x22) im=n==1 && *p==1;
            if (tag==0x8f && (n!=1 || *p)) return;
        } else if (op==START_IMS && tag==1) {
            if (n!=4) return;
            h=get32(p);
        } else if (op==START_IMS && tag==0x10) {
            if (n!=2) return;
            reason=get16(p);
        } else if (op==START_IMS && tag==0x11) {
            if (n!=4) return;
            domain=get16(p); detail=get16(p+2);
        } else if (tag==0xe0 && (op==CREATE_TEMP || op==REMOVE_TEMP)) {
            if (n!=2) return;
            o->has_detail=1; o->detail=get16(p);
        }
    }
    if (res==1 && err) {
        /* A failure paired with a real allocation is ambiguous. */
        if (id || (h && h!=UNKNOWN)) return;
#if STATUS_PROBE >= 25
        if (op==THROTTLE && a->limited!=UNKNOWN) return;
#endif
        o->state=REJECTED; o->code=(S32)err;
        a->simple=reason; a->domain=domain; a->verbose=detail;
        return;
    }
    if (res || err || o->has_detail) return;
    if (op==CREATE_TEMP && (id<6 || id==255)) return;
    if (op==START_IMS && (!h || h==UNKNOWN)) return;
    a->slot=id; a->handle=h;
    a->owned=label && apn; a->flags=pdp && pco && im;
    a->home=home && lte; a->idle=idle; a->list=list;
    o->state=ACCEPTED;
}

void session_request(const Client *api,void *h,Log log,enum Operation op,
                     const Ticket *t,Answer *a) {
    /* Request nonpersistence, a fixed PDP type, P-CSCF via PCO and IM CN.
     * The modem assigns the slot. Only one start is allowed. */
    static Byte create[]={1,1,0,0, 0x10,LABEL_SIZE,0, 0,0,0,0,0,0,0,0,0,0,0,0,0,
        0x11,1,0,TRIAL_PDP, 0x14,3,0,'i','m','s', 0x1f,1,0,1, 0x22,1,0,1, 0x8f,1,0,0};
    Byte profile[]={1,2,0,0,(Byte)t->slot};
    Byte ids[]={0x10,1,0,0},family[]={1,1,0,TRIAL_FAMILY};
    Byte start[]={0x14,3,0,'i','m','s', 0x19,1,0,TRIAL_FAMILY, 0x31,1,0,(Byte)t->slot,
#if STATUS_PROBE >= 25
        0x35,1,0,1  /* Embedded data call, as in the RM-892 MBB builder. */
#endif
    };
#if STATUS_PROBE >= 25
    Byte gpp[]={1,1,0,0};
#endif
    Byte stop[]={1,4,0,0,0,0,0};
    Byte dummy=0,*data=&dummy;
    U32 message=0,n=0,timeout=1800,size=0;
    for (U32 j=0;j<sizeof(*a);++j) ((Byte *)a)[j]=0;
    a->simple=a->domain=a->verbose=UNKNOWN;
#if STATUS_PROBE >= 25
    a->limited=UNKNOWN;
#endif
    a->result.state=MALFORMED;
    if ((op==VERIFY_TEMP || op==START_IMS || op==REMOVE_TEMP) &&
        (t->slot<6 || t->slot>=255)) return;
    switch (op) {
#if STATUS_PROBE >= 25
    case THROTTLE: message=0x6c; data=gpp; n=sizeof(gpp); break;
#endif
    case HOME: message=0x24; break;
    case IDLE: message=0x2f; break;
#if STATUS_PROBE >= 26
    case CHECK_V6: family[3]=6; message=0x4d; data=family; n=sizeof(family); break;
#endif
    case TRIAL_CLIENT: message=0x4d; data=family; n=sizeof(family); break;
    case INVENTORY: message=0x2a; data=ids; n=sizeof(ids); break;
    case CREATE_TEMP:
        if (t->slot) return;
        for (U32 i=0;i<LABEL_SIZE;++i) create[7+i]=t->label[i];
        message=0x27; data=create; n=sizeof(create); timeout=5000; break;
    case VERIFY_TEMP: message=0x2b; data=profile; n=sizeof(profile); break;
    case START_IMS: message=0x20; data=start; n=sizeof(start); timeout=45000; break;
    case STOP_OWN:
        if (!t->handle || t->handle==UNKNOWN) return;
        for (U32 i=0;i<4;++i) stop[3+i]=(Byte)(t->handle>>(8*i));
        message=0x21; data=stop; n=sizeof(stop); timeout=15000; break;
    case REMOVE_TEMP: message=0x29; data=profile; n=sizeof(profile); timeout=5000; break;
    default: return;
    }
    event(log,"operation",op);
#if STATUS_PROBE >= 25
    U32 begin=op==START_IMS ? GetTickCount() : 0;
#endif
    S32 rc=api->request(h,message,data,n,buffer,sizeof(buffer),&size,timeout);
#if STATUS_PROBE >= 25
    if (op==START_IMS) a->elapsed=GetTickCount()-begin;
#endif
    if (rc) { a->result.state=TRANSPORT; a->result.code=rc; }
    else unpack(op,t,a,size);
    for (U32 j=0;j<sizeof(buffer);++j) ((volatile Byte *)buffer)[j]=0;
    for (U32 j=0;j<sizeof(stop);++j) ((volatile Byte *)stop)[j]=0;
    event(log,"state",a->result.state);
    if (a->result.code) event(log,"code",a->result.code);
    if (a->result.has_detail) event(log,"extended",(S32)a->result.detail);
}
