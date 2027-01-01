/* One user-confirmed ordinary voice request, with the per-call LTE
 * service and TX/RX audio fields from the RM-937 comparison. No CM, IMS
 * settings, data session, registration, retry or persistent radio setting. */
#include "call_reader.h"

static void erase(void *p,U32 size) {
    for (U32 i=0;i<size;++i) ((volatile Byte *)p)[i]=0;
}
void wipe_number(LteTrial *t) {
    erase(t->number,sizeof(t->number));
    t->confirmed=0;
}
#if STATUS_PROBE == 36
static int mobile(const Byte *s) {
    if (s[0]!='+' || s[1]!='6' || s[2]!='5' || s[11]) return 0;
    if (s[3]!='8' && (s[3]!='9' || s[4]=='9')) return 0;
    for (U32 i=3;i<11;++i) if (s[i]<'0' || s[i]>'9') return 0;
    return 1;
}
/* Keep one canonical +65 destination. No short codes, 99 prefix, pauses,
 * extensions, star/hash, arbitrary URIs, newlines or international routes. */
int select_number(LteTrial *t,const U16 *p,U32 length) {
    wipe_number(t);
    if (!p || length<8 || length>32) return 0;
    Byte tmp[12]={0};
    U32 used=0;
    for (U32 k=0;k<length;++k) {
        U32 c=p[k];
        if (c==' ' || c=='-' || c==0xa0 || c==0x202f) continue;
        if (!used && c!='+') {
            tmp[0]='+'; tmp[1]='6'; tmp[2]='5'; used=3;
        }
        if (used>=11 || ((c<'0' || c>'9') && (c!='+' || used))) {
            erase(tmp,sizeof(tmp)); return 0;
        }
        tmp[used++]=(Byte)c;
    }
    int ok=used==11 && mobile(tmp);
    if (ok) for (U32 k=0;k<11;++k) t->number[k]=tmp[k];
    erase(tmp,sizeof(tmp));
    return ok;
}
#else
/* Return the exact QMI byte count, excluding the terminator. The lower
 * bound is an app policy to exclude short codes. No country is inferred. */
static U32 destination_length(const Byte *s) {
    U32 first=s[0]=='+',i=first;
    if (s[first]=='0' && (first || s[1]=='0')) return 0;
    while (i<MAX_DEST && s[i]) {
        if (s[i]<'0' || s[i]>'9') return 0;
        ++i;
    }
    return !s[i] && i-first>=7 && i-first<=MAX_DIGITS ? i : 0;
}

/* Strip visual separators only. Never guess whether a parenthesized
 * trunk zero should be dialed, or translate a carrier's access prefix. */
int select_number(LteTrial *t,const U16 *p,U32 length) {
    wipe_number(t);
    if (!p || length<7 || length>64) return 0;
    U32 used=0,group=UNKNOWN;
    for (U32 k=0;k<length;++k) {
        U32 c=p[k];
        if (c==' ' || c==0xa0 || c==0x2009 || c==0x202f) continue;
        if (c=='-' || c=='.' || c==0x2010 || c==0x2011) {
            if (!used || t->number[used-1]=='+') goto bad;
            continue;
        }
        if (c=='(' && group==UNKNOWN) { group=used; continue; }
        if (c==')' && group!=UNKNOWN && used>group) {
            if (used==group+1 && t->number[group]=='0') goto bad;
            group=UNKNOWN;
            continue;
        }
        if (used>=MAX_DEST) goto bad;
        if (c=='+' && !used && group==UNKNOWN) t->number[used++]='+';
        else if (c>='0' && c<='9') t->number[used++]=(Byte)c;
        else goto bad;
    }
    if (group==UNKNOWN && destination_length(t->number)) return 1;
bad:
    wipe_number(t);
    return 0;
}
#endif

typedef struct {
    const Client *api;
    LteTrial *t;
    void *h;
    U32 id,start,active_seen,conflict;
#if STATUS_PROBE == 39
    Log log;
#endif
} Job;

/* Only request, response and status fields used by this trial. A returned
 * handle may authorize End only after a separate fresh list check. */
static int exchange(Job *j,void *h,U32 msg,Byte *data,U32 n,Outcome *o,U32 timeout) {
    erase(o,sizeof(*o));
    o->code=j->api->request(h,msg,data,n,reply,MAX_REPLY,&o->bytes,timeout);
    erase(data,n);
    if (o->code) { o->state=TRANSPORT; return 0; }
    o->state=MALFORMED;
    return o->bytes && o->bytes<=MAX_REPLY;
}
static int control(Job *j,U32 msg,void *h,Byte *data,U32 n,Outcome *o) {
    if (!exchange(j,h,msg,data,n,o,msg==32 ? 5000 : 2000)) return 0;
    U32 result=UNKNOWN,error=0,id=UNKNOWN,cause=UNKNOWN,cc=UNKNOWN;
#if STATUS_PROBE >= 38
    U32 serving=0,roaming=UNKNOWN,seen=0;
#else
    U32 serving=0,home=0,plmn=0,seen=0;
#endif
    for (U32 at=0;at<o->bytes;) {
        if (o->bytes-at<3) return 0;
        U32 tag=reply[at],len=le16(reply+at+1);
        at+=3;
        if (len>o->bytes-at) return 0;
        const Byte *v=reply+at;
        at+=len;
        if (tag<32) {
            U32 bit=1u<<tag;
            if (seen&bit) return 0;
            seen|=bit;
        }
        if (tag==2) {
            if (len!=4) return 0;
            result=le16(v); error=le16(v+2);
        } else if (msg==0x24) {
            if (tag==1) {
                if (len<5 || len!=5u+v[4]) return 0;
                if (v[0]==1 && v[2]==1)
                    for (U32 k=5;k<len;++k) if (v[k]==8) serving=1;
#if STATUS_PROBE >= 38
            } else if (tag==16) {
                if (len!=1) return 0;
                if (v[0]<=1) roaming=v[0]==0;
            } else if (tag==18 && (len<5 || len!=5u+v[4])) return 0;
#else
            } else if (tag==16) home=len==1 && v[0]==1;
            else if (tag==18) plmn=len>=5 && len==5u+v[4] && le16(v)==525;
#endif
        } else if (tag==16) {
            if (len!=1 || !*v || *v==255) return 0;
            id=*v;
        } else if (msg==32 && tag==20) {
            if (len!=2) return 0;
            cause=le16(v);
        } else if (msg==32 && tag==18) {
            if (len!=1) return 0;
            cc=*v;
        } else if (msg==32 && tag==19) return 0;
    }
    if (msg==32) j->t->why=cause;
    if (result==1 && error) {
        if (msg==32 && id!=UNKNOWN) j->conflict=1;
        o->state=REJECTED; o->code=(S32)error;
        return 0;
    }
    if (result || error) return 0;
    if (msg==0x24) {
        o->state=ACCEPTED;
        if (!serving) j->t->gate=L"LTE";
#if STATUS_PROBE >= 38
        /* Both home and roaming are covered by the explicit rate warning.
         * Only registration, packet attachment and LTE are required. */
        j->t->roaming=roaming;
        return serving;
#else
        else if (!home) j->t->gate=L"roaming";
        else if (!plmn) j->t->gate=L"SG network";
        return serving && home && plmn;
#endif
    }
    if (msg==32) {
        if ((cc!=UNKNOWN && cc!=0) || id==UNKNOWN) return 0;
        j->id=id;
        j->t->has_id=1;
    } else if (id!=UNKNOWN && id!=j->id) return 0;
    o->state=ACCEPTED;
    return 1;
}

static int serving_lte(Job *j) {
    static const Service nas={4,1,3,MAX_REPLY,{0}};
    LteTrial *t=j->t;
    void *h=open_service(j->api,&nas,0,0);
    if (!h) return 0;
    ++t->opened;
    Byte empty=0;
    int ok=control(j,0x24,h,&empty,0,&t->home);
    erase(reply,sizeof(reply));
    if (j->api->release(h)) return 0;
    ++t->released;
    return ok;
}

enum { INVALID, EMPTY, ACTIVE, CLEARING, UNRELATED };
static U32 current(Job *j,Outcome *o) {
    Byte empty=0;
    if (!exchange(j,j->h,47,&empty,0,o,1000) ||
        !decode(reply,o->bytes,0,o)) return INVALID;
    /* decode checked all lengths, counts, enums and duplicates. Only a
     * single nonconference outgoing voice row can authorize End. */
    for (U32 at=0;at<o->bytes;at+=3+le16(reply+at+1)) if (reply[at]==16) {
        const Byte *q=reply+at+4;
        if (!q[-1]) return EMPTY;
        if (q[-1]!=1 || q[0]!=j->id || q[3]!=1 || (q[2]!=0 && q[2]!=2) || q[5])
            return UNRELATED;
        if (q[1]==8 || q[1]==9) return CLEARING;
        if (q[1]==1 || q[1]==3 || q[1]==4 || q[1]==5 || q[1]==6) return ACTIVE;
        return UNRELATED;
    }
    return INVALID;
}
static int continuous(Job *j) {
    U32 n=READ(capture.used);
    if (n>LIMIT || READ(capture.end_seen)) return 0;
    for (U32 i=0;i<n;++i) {
        Row *r=capture.rows+i;
        if (!READ(r->valid) || r->ambiguous || r->ignore ||
            r->id!=j->id || r->state==8 || r->state==9) return 0;
    }
    return 1;
}

#if STATUS_PROBE == 39
/* Persist the first verified observation promptly. Only the worker writes
 * the log. Never block the indication callback or copy a number / call ID. */
static void first_observation(Job *j,U32 *saved) {
    if (*saved || !j->t->has_id || j->conflict || !READ(capture.used)) return;
    const Row *r=capture.rows;
    if (!READ(r->valid) || r->ignore || r->ambiguous || r->id!=j->id) return;
    *saved=1;
    event(j->log,"state",(S32)r->state);
    event(j->log,"kind",(S32)r->type);
    event(j->log,"mode",(S32)r->mode);
}
static void save_outcome(Log log,const LteTrial *t) {
    const CallWatch *w=&t->watch;
    if (t->requested) {
        event(log,"why",(S32)w->reason);
        event(log,"state",(S32)w->best_state);
        event(log,"kind",(S32)w->best_type);
        event(log,"mode",(S32)w->best_mode);
        event(log,"setup",(S32)w->setup);
        event(log,"alert",(S32)w->alert);
        event(log,"ip",(S32)w->ip_lte);
        event(log,"talk",(S32)w->talk);
        event(log,"ended",(S32)w->ended);
        event(log,"elapsed",(S32)w->elapsed);
        event(log,"gap",(S32)w->gap);
        event(log,"hidden",(S32)READ(t->hidden));
        if (t->end.state==SKIPPED) event(log,"stop",0);
    }
}
#endif
static void observe(Job *j) {
    LteTrial *t=j->t;
    CallWatch *w=&t->watch;
    U32 empties=0,last=GetTickCount(),clearing=0;
#if STATUS_PROBE == 39
    U32 saved=0;
    if (last-j->start>3500) j->conflict=1;
#endif
    for (U32 k=0;k<86;++k) {
        U32 now=GetTickCount();
        if (k && now-last>w->gap) w->gap=now-last;
        /* A long suspension could hide ID reuse. Do not act on a stale ID. */
        if (k && now-last>3500) j->conflict=1;
        last=now;
        Outcome o;
        U32 state=current(j,&o);
        erase(reply,sizeof(reply));
        ++w->polls;
        if (state!=INVALID) ++w->lists;
        else if (o.state==ACCEPTED) ++w->missing;
        else ++w->bad;
        if (state==UNRELATED) j->conflict=1;
        if (state==CLEARING) clearing=1;
        if (state==EMPTY) {
            if (j->active_seen) clearing=1;
            ++empties;
        } else empties=0;
        U32 age=GetTickCount()-j->start;
        if (empties>=3 && (clearing || READ(capture.end_seen) ||
            t->dial.state==REJECTED || age>=3000)) { t->empty=1; break; }
        if (state==ACTIVE) j->active_seen=1;
        if (READ(w->finish)) t->manual=1;
        if (age>=15000) t->timer=1;
        if (state==ACTIVE && t->has_id && (t->manual || t->timer) &&
            !j->conflict && !clearing && !t->end.state && age<20000 &&
            GetTickCount()-now<1500 && continuous(j)) {
            Byte target[4]={1,1,0,(Byte)j->id};
            control(j,0x21,j->h,target,sizeof(target),&t->end);
            erase(reply,sizeof(reply));
#if STATUS_PROBE == 39
            event(j->log,"stop",t->manual ? 1 : 2);
#endif
        }
#if STATUS_PROBE == 39
        first_observation(j,&saved);
#endif
        /* Prompt the user immediately if the call cannot safely be
         * controlled. A release does not itself terminate a voice call. */
        if (j->conflict || (t->manual && !t->has_id && state!=EMPTY) ||
            (t->end.state && t->end.state!=ACCEPTED)) break;
        if (age>=21000 || (t->dial.state==REJECTED && age>=4000)) break;
        Sleep(250);
    }
    w->elapsed=GetTickCount()-j->start;
}

static void attempt(Job *j) {
    LteTrial *t=j->t;
    t->gate=L"idle";
    U32 before=current(j,&t->idle);
    erase(reply,sizeof(reply));
    if (before!=EMPTY || READ(capture.used) || READ(capture.bad)) {
        if (before!=INVALID || READ(capture.used)) t->gate=L"busy";
        return;
    }
#if STATUS_PROBE == 39
    /* Change exactly the voice type from 0 (automatic) to 2 (IP voice).
     * Same LTE service, TX/RX audio and manually confirmed number. */
    static const Byte tail[]={16,1,0,2,22,4,0,6,0,0,0,24,8,0,3,0,0,0,0,0,0,0};
    t->gate=L"report";
    if (!local_report_ok()) return;
    event(j->log,"armed",1);
    if (!local_report_ok()) return;
    if (READ(capture.used) || READ(capture.bad)) { t->gate=L"busy"; return; }
    if (READ(t->hidden)) { t->gate=L"hidden"; return; }
#else
    /* The dialer uses the same local destination shown at confirmation.
     * Type=ordinary voice, service=LTE, audio=TX and RX. */
    static const Byte tail[]={16,1,0,0,22,4,0,6,0,0,0,24,8,0,3,0,0,0,0,0,0,0};
#endif
#if STATUS_PROBE == 36
    Byte data[36]={1,11,0};
    _Static_assert(sizeof(data)==3+11+sizeof(tail),"dial body");
    t->gate=L"confirmation";
    if (t->confirmed!=1 || !mobile(t->number) || GetTickCount()-t->stamp>5000 ||
        READ(t->watch.finish)) return;
    for (U32 k=0;k<11;++k) data[3+k]=t->number[k];
    for (U32 k=0;k<sizeof(tail);++k) data[14+k]=tail[k];
    U32 size=sizeof(data);
#else
    U32 len=destination_length(t->number);
    t->gate=L"confirmation";
    if (t->confirmed!=1 || !len || GetTickCount()-t->stamp>5000 ||
        READ(t->watch.finish)) return;
    Byte data[3+MAX_DEST+sizeof(tail)];
    data[0]=1; data[1]=(Byte)len; data[2]=0;
    for (U32 k=0;k<len;++k) data[3+k]=t->number[k];
    for (U32 k=0;k<sizeof(tail);++k) data[3+len+k]=tail[k];
    U32 size=3+len+sizeof(tail);
#endif
    wipe_number(t);
    t->gate=L"OK";
    j->start=GetTickCount();
    t->requested=1;
    control(j,0x20,j->h,data,size,&t->dial);
    t->ms=GetTickCount()-j->start;
    erase(reply,sizeof(reply));
#if STATUS_PROBE == 39
    event(j->log,"dial_state",(S32)t->dial.state);
    if (t->dial.state==REJECTED) event(j->log,"qmi",t->dial.code);
    if (t->why!=UNKNOWN) event(j->log,"dial_why",(S32)t->why);
    event(j->log,"ms",(S32)t->ms);
#endif
    observe(j);
}
U32 try_lte_call(const Client *api,Log log,LteTrial *t) {
    static U32 consumed;
    if (consumed) return 1;
    consumed=1;
#if STATUS_PROBE == 39
    Job j={api,t,0,UNKNOWN,0,0,0,log};
#else
    Job j={api,t,0,UNKNOWN,0,0,0};
#endif
    CallWatch *w=&t->watch;
    w->reason=w->best_type=w->best_state=w->best_mode=t->why=UNKNOWN;
#if STATUS_PROBE >= 38
    t->gate=L"service";
    t->roaming=UNKNOWN;
#else
    t->gate=L"home";
#endif
    if (serving_lte(&j)) {
        t->gate=L"VOICE";
        j.h=open_voice(api);
        if (j.h) {
            ++t->opened;
            WRITE(capture.client,j.h);
            attempt(&j);
            WRITE(capture.client,0);
            if (!api->release(j.h)) ++t->released;
            if (t->requested) summarize(w);
        }
    }
    wipe_number(t);
    if (t->requested && (!t->empty || j.conflict || w->mixed || w->other ||
        (t->dial.state!=REJECTED && (!t->has_id || !w->seen)) ||
        (t->end.state!=SKIPPED && t->end.state!=ACCEPTED))) t->check=1;
    if (t->opened!=t->released) t->check=1;
#if STATUS_PROBE == 39
    save_outcome(log,t);
#endif
    event(log,"requested",(S32)t->requested);
    event(log,"dial_state",(S32)t->dial.state);
    event(log,"empty",(S32)t->empty);
    event(log,"check",(S32)t->check);
    if (t->check) return 4;
    if (!t->requested) return 1;
    if (t->dial.state==REJECTED) return 2;
    return w->connected ? 0 : 3;
}
