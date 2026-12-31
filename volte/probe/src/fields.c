/* Handset reads only. Query optional field declarations using VOICE 0x1F.
 * A subject byte in the five-byte query is never a QMI command to execute. */
#include "platform.h"

void init_fields(Radio *r) {
    r->revision=r->tty=r->tty_selector=r->domain_selector=r->info=UNKNOWN;
    r->type=r->service=r->audio=r->video=UNKNOWN;
}

typedef struct { const Byte *p; U32 n; } Field;
static U32 le16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }

static U32 bit(const Field *field,U32 id) {
    U32 i=(id-16)/8;
    if (!field->p || i>=field->p[0]) return UNKNOWN;
    return (field->p[1+i]>>(id&7))&1;
}

static int numeric(Byte c) { return (c>='0' && c<='9') || c=='.'; }
static U32 revision(const Field *s) {
    /* Public release marker in the SG image header. Never print device text. */
    static const Byte marker[]="14.15.000";
    U32 n=sizeof(marker)-1;
    for (U32 i=0;i+n<=s->n;++i) {
        if ((i && numeric(s->p[i-1])) || (i+n<s->n && numeric(s->p[i+n]))) continue;
        U32 j=0;
        while (j<n && s->p[i+j]==marker[j]) ++j;
        if (j==n) return 1;
    }
    return 0;
}

static void parse(Radio *r,Outcome *o,U32 sid,U32 subject,const Byte *p) {
    U32 at=0,n=o->bytes,result=UNKNOWN,err=0;
    Field rev={0},tty={0},masks[3]={0};
    o->state=MALFORMED;
    if (n>MAX_REPLY) return;
    while (at<n) {
        if (n-at<3) return;
        U32 tag=p[at],len=le16(p+at+1);
        at+=3;
        if (len>n-at) return;
        Field *take=0;
        if (tag==2) {
            if (len!=4 || result!=UNKNOWN) return;
            result=le16(p+at); err=le16(p+at+2);
        } else if (sid==2 && tag==1) take=&rev;
        else if (sid==9 && !subject && tag==0x13) take=&tty;
        else if (subject && tag>=0x10 && tag<=0x12) take=&masks[tag-0x10];
        if (take) {
            if (take->p) return;
            take->p=p+at; take->n=len;
        }
        at+=len;
    }
    if (result==1 && err) { o->state=REJECTED; o->code=(S32)err; return; }
    if (result || err) return;
    if (sid==2) {
        if (!rev.n || rev.n>256) return;
        r->revision=revision(&rev);
    } else if (!subject) {
        if (tty.p && tty.n!=1) return;
        r->tty=tty.p ? 1 : 0; /* Presence only. Discard the actual setting. */
    } else {
        for (U32 i=0;i<3;++i) {
            const Field *f=&masks[i];
            if (f->p && (!f->n || f->p[0]>32 || f->n!=1u+f->p[0])) return;
        }
        if (subject==0x41) {
            r->tty_selector=bit(&masks[0],0x13);
            r->domain_selector=bit(&masks[0],0x18);
        } else if (subject==0x2f) {
            r->info=bit(&masks[1],0x10); /* Response, not request. */
        } else if (subject==0x20) {
            r->type=bit(&masks[0],0x10);
            r->service=bit(&masks[0],0x16);
            r->audio=bit(&masks[0],0x18);
            r->video=bit(&masks[0],0x19);
        }
    }
    o->state=ACCEPTED;
}

void field_read(const Client *api,void *h,Radio *r,Outcome *o,U32 sid,U32 step,Byte *reply) {
    U32 subject=0;
    if (sid==2 && !step) {
        Byte empty=0;
        o->code=api->request(h,0x23,&empty,0,reply,MAX_REPLY,&o->bytes,TIMEOUT_MS);
    } else if (sid==9 && !step) {
        Byte tty[]={0x13,1,0,1};
        o->code=api->request(h,0x41,tty,sizeof(tty),reply,MAX_REPLY,&o->bytes,TIMEOUT_MS);
    } else if (sid==9 && step>=1 && step<=3) {
        static const Byte targets[]={0x41,0x2f,0x20};
        Byte query[]={1,2,0,targets[step-1],0};
        subject=query[3];
        o->code=api->request(h,0x1f,query,sizeof(query),reply,MAX_REPLY,&o->bytes,TIMEOUT_MS);
    } else { o->state=MALFORMED; return; }
    if (o->code) o->state=TRANSPORT;
    else parse(r,o,sid,subject,reply);
}
