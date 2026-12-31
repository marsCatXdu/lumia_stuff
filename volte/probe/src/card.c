/* RM-892 single-slot readback. Only aggregates are ever copied to the UI.
 * Neither parser retains a handle, card ID, application ID, label or PIN data. */
#include "platform.h"

static U32 get16(const Byte *p) { return p[0] | ((U32)p[1]<<8); }
static U32 get32(const Byte *p) { return get16(p) | (get16(p+2)<<16); }

void unknown_card(Card *s) {
    s->total=s->usim=s->isim=s->usim_ready=s->isim_ready=s->mf=UNKNOWN;
}

/* Type flags count known applications. With an unclassified entry, an
 * observed type is still present but a zero could be a false negative. */
static void counts(Card *s,U32 n,U32 usim,U32 isim,U32 other) {
    s->total=n;
    s->usim=usim ? 1 : (other || !n ? UNKNOWN : 0);
    s->isim=isim ? 1 : (other || !n ? UNKNOWN : 0);
}

int windows_card(Card *s,const Byte *p,U32 n) {
    /* GetCardInfoClass::Execute allocates 28 + 324 * count. */
    if (n<28 || get32(p)!=n || (get32(p+4)&12)!=12) return 0;
    U32 total=get32(p+24);
    if (total>9 || n!=28+324*total) return 0;
    U32 usim=0,isim=0,other=0,mf=0;
    for (U32 i=0;i<total;++i) {
        const Byte *q=p+28+324*i;
        if (get32(q)!=324 || !(get32(q+4)&2)) return 0;
        U32 kind=get32(q+12);
        if (kind==2) ++mf;
        if (kind==5) ++usim;
        if (kind==7) ++isim;
        if (kind<2 || kind>7) ++other;
    }
    counts(s,total,usim,isim,other);
    s->mf=mf ? 1 : (other || !total ? UNKNOWN : 0);
    return 1;
}

#if STATUS_PROBE == 14
static U32 readiness(U32 old,U32 state) {
    if (old==1 || state==7) return 1;
    return !state || state>7 ? UNKNOWN : old;
}

static int modem_card(Card *s,const Byte *p,U32 n,const Byte *valid,U32 nv) {
    /* Only slot zero is compared with Windows. A legacy response may
     * include a second logical slot. Check both lengths and skip slot one.
     * 0x11 is hot-swap status. Only 0x12 can invalidate this card record. */
    if (!p || n<15 || !p[8] || p[8]>2 || p[9]!=1) return 0;
    U32 slots=p[8],at=9,usim=0,isim=0,other=0,u_ready=0,i_ready=0;
    if (valid && (nv!=1+slots || valid[0]!=slots || valid[1]!=1)) return 0;
    for (U32 i=0;i<slots;++i) {
        if (n-at<6) return 0;
        U32 apps=p[at+5];
        at+=6;
        if (apps>8) return 0;
        for (U32 j=0;j<apps;++j) {
            if (n-at<14) return 0;
            U32 kind=p[at],state=p[at+1],len=p[at+6];
            if (len>32 || len>n-at-14) return 0;
            if (!i) {
                if (kind==2) { ++usim; u_ready=readiness(u_ready,state); }
                if (kind==5) { ++isim; i_ready=readiness(i_ready,state); }
                if (!kind || kind>5) ++other;
            }
            at+=14+len; /* Skip the variable ID and all seven security fields. */
        }
    }
    if (at!=n) return 0;
    counts(s,p[14],usim,isim,other);
    if (usim) s->usim_ready=u_ready;
    if (isim) s->isim_ready=i_ready;
    return 1;
}

/* Validate the entire frame before publishing any optional fields. */
void card_reply(Radio *r,Outcome *o,U32 sid,U32 msg,const Byte *p) {
    U32 at=0,n=o->bytes,status=UNKNOWN,error=0;
    const Byte *fields[5]={0};
    U32 lengths[5]={0};
    o->state=MALFORMED;
    if (n>MAX_REPLY) return;
    while (at<n) {
        if (n-at<3) return;
        U32 tag=p[at],len=get16(p+at+1);
        at+=3;
        if (len>n-at) return;
        if (tag==2) {
            if (len!=4 || status!=UNKNOWN) return;
            status=get16(p+at); error=get16(p+at+2);
        } else if (tag>=0x10 && tag<=0x14) {
            U32 k=tag-0x10;
            if (fields[k]) return;
            fields[k]=p+at;
            lengths[k]=len;
        }
        at+=len;
    }
    if (status==1 && error) { o->state=REJECTED; o->code=(S32)error; return; }
    if (status || error) return;
    if (sid==11 && msg==0x2f) {
        if (!modem_card(&r->modem,fields[0],lengths[0],fields[2],lengths[2])) return;
    } else if (sid==33 && msg==0x20) {
        if (fields[0] && (lengths[0]!=1 || fields[0][0]>1)) return;
        if (fields[2] && (lengths[2]!=4 || get32(fields[2])>255)) return;
        if (fields[0]) r->registered=fields[0][0];
        if (fields[2]) r->reg_state=get32(fields[2]);
    } else if (sid==33 && msg==0x21) {
        if (fields[1] && (lengths[1]!=4 || get32(fields[1])>2)) return;
        if (fields[4] && (lengths[4]!=4 || get32(fields[4])>255)) return;
        if (fields[1]) r->voice=get32(fields[1]);
        if (fields[4]) r->rat=get32(fields[4]);
    }
    o->state=ACCEPTED;
}
#endif
