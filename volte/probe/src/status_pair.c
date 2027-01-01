/* IPC endpoint selection and empty-body registration and service reads. */
#include "platform.h"

static Byte reply[MAX_REPLY];

#if STATUS_PROBE != 23 && STATUS_PROBE != 27
#if STATUS_PROBE == 18
static
#endif
S32 open_ipc(const Client *api,const Service *service,Indication cb,
             void *context,void **client) {
    static Endpoint slots[2][MAX_ENDPOINTS];
    Endpoint *entries=slots[service->id==0x21];
    U32 count=MAX_ENDPOINTS,total=0;
    S32 rc=api->list(service,entries,&count,&total);
    if (rc) return rc;
    if (!count || count>MAX_ENDPOINTS || count>total) return -100;
#if STATUS_PROBE == 19
    if (count!=total) return -100;
#endif
    const Endpoint *selected=0;
    for (U32 i=0;i<count;++i) {
        const Endpoint *ep=&entries[i];
        if (ep->transport) continue; /* No QMUX fallback. */
        /* RM-892 QCCI RVAs 0x52ee..0x530e copy the version, instance and
         * processor/port pair from the IPC directory. Preserve the port. */
        if (selected || ep->version!=1 || ep->instance || ep->opaque[0]) return -101;
        selected=ep;
    }
    if (!selected) return -102;
    rc=api->open(selected,service,cb,context,0,client);
    return !rc && !*client ? -103 : rc;
}

#if STATUS_PROBE == 18
S32 open_imsa(const Client *api,void **client) {
    static const Service imsa={4,1,0x21,MAX_REPLY,{0}};
    return open_ipc(api,&imsa,0,0,client);
}
#endif

#endif

static U32 le16(const Byte *p) { return p[0]+256u*p[1]; }

static void parse(Outcome *o,Snapshot *s,U32 index,U32 *mode,U32 scalar_tag) {
    U32 result=UNKNOWN,error=0,a=UNKNOWN,b=UNKNOWN,seen=0;
    o->state=MALFORMED;
    if (o->bytes>MAX_REPLY) return;
    for (U32 pos=0;pos<o->bytes;) {
        if (o->bytes-pos<3) return;
        U32 tag=reply[pos],n=le16(reply+pos+1);
        pos+=3;
        if (n>o->bytes-pos) return;
        const Byte *p=reply+pos;
        pos+=n;
        if (tag==2) {
            if (result!=UNKNOWN || n!=4) return;
            result=le16(p); error=le16(p+2);
            continue;
        }
        if (!s) {
            /* IMS test/VoLTE flags and WMS registration are booleans. */
            if (mode && tag==scalar_tag) {
                if (a!=UNKNOWN || n!=1 || *p>1) return;
                a=*p;
            }
            continue;
        }
        U32 bit=tag==(index ? 0x11u : 0x10u) ? 1 :
                tag==(index ? 0x14u : 0x12u) ? 2 : 0;
        if (!bit) continue;
        U32 width=(!index && bit==1) ? 1 : 4;
        if ((seen & bit) || n!=width) return;
        seen|=bit;
        U32 v=width==1 ? p[0] : le16(p)+(le16(p+2)<<16);
        if (bit==1) a=v;
        else b=v;
    }
    if (result==1 && error) { o->state=REJECTED; o->code=(S32)error; return; }
    if (result || error) return;
    o->state=ACCEPTED;
    if (mode) *mode=a;
    if (!s) return;
    if (index) { s->voice=a; s->rat=b; }
    else { s->registered=a; s->registration=b; }
}

static void query(const Client *api,void *client,U32 msg,Byte *data,U32 n,
                  Outcome *o,Snapshot *s,U32 index,U32 *mode) {
    o->code=api->request(client,msg,data,n,reply,sizeof(reply),&o->bytes,1000);
    if (o->code) o->state=TRANSPORT;
    else parse(o,s,index,mode,msg==0x48 ? 0x10 : 0x13);
    for (U32 i=0;i<sizeof(reply);++i) ((volatile Byte *)reply)[i]=0;
}

void status_get(const Client *api,void *client,Snapshot *s,U32 index) {
    if (index>1) return;
    Byte empty=0;
    query(api,client,index ? 0x21 : 0x20,&empty,0,&s->result[index],s,index,0);
}

#if STATUS_PROBE == 23
void status_flag(const Client *api,void *client,Outcome *o,U32 *value,U32 kind) {
    static const Byte messages[]={0x26,0x37,0x48};
    Byte empty=0;
    if (kind<3) query(api,client,messages[kind],&empty,0,o,0,0,value);
}
#endif

#if STATUS_PROBE == 19
void get_manager(const Client *api,void *client,Outcome *o,U32 *mode) {
    Byte empty=0;
    query(api,client,0x26,&empty,0,o,0,0,mode);
}

/* RM-937 WMRil initialization requests, or the same flags cleared. */
void notifications(const Client *api,void *client,Outcome *o,U32 imsa,Byte enable) {
    Byte settings[]={0x13,1,0,enable};
    Byte services[]={0x11,1,0,enable,0x12,1,0,enable};
    if (imsa) query(api,client,0x22,services,sizeof(services),o,0,0,0);
    else query(api,client,0x2a,settings,sizeof(settings),o,0,0,0);
}
#endif
