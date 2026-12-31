/* Reuse one actual IPC endpoint throughout the comparison. Empty-body
 * registration + service status reads only. No subscriptions or settings. */
#include "platform.h"

static const Service imsa={4,1,0x21,MAX_REPLY,{0}};
static Byte reply[MAX_REPLY];

S32 open_imsa(const Client *api,void **client) {
    static Endpoint entries[MAX_ENDPOINTS];
    U32 count=MAX_ENDPOINTS,total=0;
    S32 rc=api->list(&imsa,entries,&count,&total);
    if (rc) return rc;
    if (!count || count>MAX_ENDPOINTS || count>total) return -100;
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
    rc=api->open(selected,&imsa,0,0,0,client);
    return !rc && !*client ? -103 : rc;
}

static U32 le16(const Byte *p) { return p[0]+256u*p[1]; }

static void parse(Snapshot *s,U32 index) {
    Outcome *o=&s->result[index];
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
    if (index) { s->voice=a; s->rat=b; }
    else { s->registered=a; s->registration=b; }
}

void status_get(const Client *api,void *client,Snapshot *s,U32 index) {
    if (index>1) return;
    Outcome *o=&s->result[index];
    Byte empty=0;
    o->code=api->request(client,index ? 0x21 : 0x20,&empty,0,
                         reply,sizeof(reply),&o->bytes,1000);
    if (o->code) o->state=TRANSPORT;
    else parse(s,index);
    for (U32 i=0;i<sizeof(reply);++i) ((volatile Byte *)reply)[i]=0;
}
