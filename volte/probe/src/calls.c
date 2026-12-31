/* VOICE v2 GET_ALL_CALL_INFO. Keep aggregate counts only. */
#include "platform.h"

static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }

void call_reply(Radio *r,Outcome *o,const Byte *p) {
    U32 at=0,n=o->bytes,status=UNKNOWN,error=0,bytes=0;
    const Byte *list=0;
    o->state=MALFORMED;
    if (n>MAX_REPLY) return;
    while (at<n) {
        if (n-at<3) return;
        U32 tag=p[at],len=le16(p+at+1);
        at+=3;
        if (len>n-at) return;
        if (tag==2) {
            if (len!=4 || status!=UNKNOWN) return;
            status=le16(p+at); error=le16(p+at+2);
        } else if (tag==0x10) {
            if (list) return;
            list=p+at; bytes=len;
        }
        at+=len; /* Skip numbers, names and all other optional fields. */
    }
    if (status==1 && error) { o->state=REJECTED; o->code=(S32)error; return; }
    if (status || error) return;
    if (!list) { o->state=ACCEPTED; return; } /* Missing is different from empty. */
    if (!bytes || list[0]>7 || bytes!=1+7u*list[0]) return;
    U32 talking=0,ip=0,lte=0,both=0,connected=0;
    for (U32 i=0;i<list[0];++i) {
        const Byte *q=list+1+7*i;
        for (U32 j=0;j<i;++j) if (q[0]==list[1+7*j]) return;
        if (!q[1] || q[1]>10 || q[2]==1 || q[2]>11 || !q[3] || q[3]>2 ||
            q[4]>7 || q[5]>1 || q[6]>1) return;
        U32 talk=q[1]==3,voice_ip=q[2]==2,on_lte=q[4]==4;
        talking+=talk;
        ip+=voice_ip;
        lte+=on_lte;
        both+=voice_ip && on_lte;
        connected+=voice_ip && on_lte && talk;
    }
    r->calls=list[0]; r->speaking=talking;
    r->ip=ip; r->lte=lte; r->ip_lte=both; r->connected=connected;
    o->state=ACCEPTED;
}
