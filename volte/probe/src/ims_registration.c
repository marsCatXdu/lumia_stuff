/* WP8.1 RM-892. Read the registration manager, trigger registration via
 * its test-mode switch only on consent, and query IMSA independently.
 * All services use a single unambiguous QMUX 1.16 endpoint each. */
#include "platform.h"

static const Service nas={4,1,3,MAX_REPLY,{0}},voice={4,2,9,MAX_REPLY,{0}},
    ims={4,1,18,MAX_REPLY,{0}},imsa={4,1,33,MAX_REPLY,{0}};
static Byte reply[MAX_REPLY];
static U32 le16(const Byte *p) { return p[0]|((U32)p[1]<<8); }
static U32 le32(const Byte *p) { return le16(p)|(le16(p+2)<<16); }
static void erase(void *p,U32 n) {
    while (n) ((volatile Byte *)p)[--n]=0;
}
static void reset(ImsStatus *s) {
    erase(s,sizeof(*s));
    s->mode=s->windows=s->registered=s->state=s->failure=s->voice=s->rat=UNKNOWN;
    s->support=s->domain=UNKNOWN;
}

/* Do not reduce protocol errors, conflicting flags or absent fields to 0.
 * Older IMSA replies have only a registration Boolean. Newer successful
 * replies can report a distinct registering or limited state. */
int ims_active(const ImsStatus *s) {
    if (s->registration.state!=ACCEPTED) return 0;
    if (s->state!=UNKNOWN) return s->state==2 && s->registered!=0;
    return s->registered==1;
}
int ims_voice(const ImsStatus *s) {
    return ims_active(s) && s->service.state==ACCEPTED && s->voice==2 && s->rat==1;
}

typedef struct { const Client *api; Registration *r; Log log; } Job;
static void *connect(Job *j,const Service *service) {
    Endpoint list[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,total=0;
    if (j->api->list(service,list,&n,&total) || !n || n>MAX_ENDPOINTS || n!=total)
        return 0;
    const Endpoint *target=0;
    for (U32 k=0;k<n;k++) {
        const Endpoint *e=&list[k];
        if (e->transport!=1 || e->instance!=16) continue;
        if (target || e->version!=service->major) return 0;
        target=e;
    }
    void *h=0;
    if (!target || j->api->open(target,service,0,0,0,&h) || !h) return 0;
    ++j->r->opened;
    return h;
}
static int disconnect(Job *j,void *h) {
    if (j->api->release(h)) return 0;
    ++j->r->released;
    return 1;
}

enum Operation { ATTACHED, IDLE, DOMAIN, MODE, REG, VOIP, SET_MODE };
static int decode(enum Operation op,Outcome *out,ImsStatus *s,Registration *r) {
    U32 result=UNKNOWN,err=0,seen[8]={0},a=UNKNOWN,b=UNKNOWN,c=UNKNOWN,ok=0;
    for (U32 i=0;i<out->bytes;) {
        if (out->bytes-i<3) return 0;
        U32 tag=reply[i],n=le16(reply+i+1),mask=1u<<(tag&31);
        i+=3;
        if (n>out->bytes-i || (seen[tag>>5]&mask)) return 0;
        seen[tag>>5]|=mask;
        const Byte *v=reply+i;
        i+=n;
        if (tag==2) {
            if (n!=4) return 0;
            result=le16(v); err=le16(v+2);
        } else if (op==ATTACHED && tag==1) {
            if (n<5 || n!=5u+v[4]) return 0;
            if (v[0]==1 && v[2]==1)
                for (U32 z=5;z<n;z++) if (v[z]==8) ok=1;
        } else if (op==ATTACHED && tag==16) {
            if (n!=1) return 0;
            if (*v<=1) a=*v==0;
        } else if (op==IDLE && tag==16) {
            if (!n || n!=1+7u*v[0]) return 0;
            ok=!*v;
        } else if ((op==MODE && tag==0x13) || (op==REG && tag==0x10) ||
                   (op==DOMAIN && tag==0x29)) {
            if (n!=1 || *v>1) return 0;
            a=*v;
        } else if (op==DOMAIN && tag==0x2a) {
            if (n!=4 || le32(v)>3) return 0;
            b=le32(v);
        } else if (op==REG && tag==0x11) {
            if (n!=2) return 0;
            c=le16(v);
        } else if (op==REG && tag==0x12) {
            if (n!=4 || le32(v)>3) return 0;
            b=le32(v);
        } else if (op==VOIP && (tag==0x11 || tag==0x14)) {
            if (n!=4 || le32(v)>2) return 0;
            if (tag==0x11) a=le32(v); else b=le32(v);
        } else if (op==SET_MODE && tag==0x10) {
            if (n!=1) return 0;
            out->has_detail=1; out->detail=*v;
        }
    }
    if (result==1 && err) {
        out->state=REJECTED; out->code=(S32)err;
        return 0;
    }
    if (result || err) return 0;
    if (op==SET_MODE && out->has_detail && out->detail) return 0;
    out->state=ACCEPTED;
    switch (op) {
    case ATTACHED: r->roaming=a; return ok;
    case IDLE: return ok;
    case MODE: s->mode=a; break;
    case DOMAIN: s->support=a; s->domain=b; break;
    case REG: s->registered=a; s->state=b; s->failure=c; break;
    case VOIP: s->voice=a; s->rat=b; break;
    default: break;
    }
    return 1;
}

/* No arbitrary message, APN, address, token, or user-supplied bytes.
 * For IMS 0x21, only TLV 0x12 is present. All GETs have empty bodies. */
static int request(Job *j,void *h,enum Operation op,Outcome *o,ImsStatus *s) {
    static const Byte mid[]={0x24,0x2f,0x4d,0x26,0x20,0x21,0x21};
    Byte data[]={0x12,1,0,(Byte)(j->r->approved==RESTORE)};
    int write=op==SET_MODE;
    erase(o,sizeof(*o));
    U32 start=GetTickCount();
    S32 rc=j->api->request(h,mid[op],data,write ? 4 : 0,reply,
                           MAX_REPLY,&o->bytes,write ? 3500 : 1200);
    if (write) j->r->write_ms=GetTickCount()-start;
    int success=0;
    if (rc) { o->state=TRANSPORT; o->code=rc; }
    else {
        o->state=MALFORMED;
        if (o->bytes<=MAX_REPLY) success=decode(op,o,s,j->r);
    }
    erase(reply,sizeof(reply));
    event(j->log,"query",(S32)op);
    event(j->log,"result",(S32)o->state);
    if (o->code) event(j->log,"code",o->code);
    return success;
}
static int once(Job *j,const Service *svc,enum Operation op,Outcome *o,ImsStatus *s) {
    void *h=connect(j,svc);
    if (!h) return 0;
    int ok=request(j,h,op,o,s);
    return disconnect(j,h) && ok;
}
static int status(Job *j,ImsStatus *s) {
    reset(s);
    void *h=connect(j,&imsa);
    if (!h) return 0;
    request(j,h,REG,&s->registration,s);
    request(j,h,VOIP,&s->service,s);
    if (!disconnect(j,h)) return 0;
    if (s->registered!=UNKNOWN) event(j->log,"registered",s->registered);
    if (s->state!=UNKNOWN) event(j->log,"reg_state",s->state);
    if (s->failure!=UNKNOWN) event(j->log,"reg_error",s->failure);
    if (s->voice!=UNKNOWN) event(j->log,"voice",s->voice);
    if (s->rat!=UNKNOWN) event(j->log,"rat",s->rat);
    return 1;
}

/* A create-only local record survives termination before a reply. A short
 * write, stale file or unreadable state cannot authorize another request.
 * Keep the 0.40 record format and names across upgrades. Unknown is 0xff,
 * which can never meet the known-1 condition for restoration. */
WIN U32 ReadFile(Handle,void *,U32,U32 *,void *);
enum { FRESH, CAN_RESTORE, LOCKED };
static int marker(Wide *dst,const Wide *folder,int back) {
    const Wide *suffix=back ? L"\\Ims40-restore.bin" : L"\\Ims40-register.bin";
    U32 i=0;
    if (!folder || !*folder) return 0;
    while (folder[i] && i<PATH_CAP-24) { dst[i]=folder[i]; ++i; }
    if (folder[i]) return 0;
    while (*suffix) dst[i++]=*suffix++;
    dst[i]=0;
    return 1;
}
static U32 history(const Wide *folder) {
    Wide file[PATH_CAP];
    for (U32 back=1;;--back) {
        if (!marker(file,folder,back)) return LOCKED;
        Handle h=CreateFileW(file,0x80000000u,1,0,3,0x80,0);
        if (h==BAD) {
            if (GetLastError()!=2) return LOCKED;
            if (!back) return FRESH;
            continue;
        }
        Byte data[6];
        U32 n=0;
        int valid=!back && ReadFile(h,data,sizeof(data),&n,0) && n==5 &&
            data[0]=='I' && data[1]=='M' && data[2]==40 && data[3]==1 && data[4]=='A';
        return CloseHandle(h) && valid ? CAN_RESTORE : LOCKED;
    }
}
static int store(Handle h,const Byte *data,U32 n) {
    U32 wrote=0;
    return WriteFile(h,data,n,&wrote,0) && wrote==n && FlushFileBuffers(h);
}
static Handle reserve(const Wide *folder,Registration *r) {
    Wide file[PATH_CAP];
    if (!marker(file,folder,r->approved==RESTORE)) return BAD;
    Handle h=CreateFileW(file,0x40000000u,0,0,1,0x80,0);
    if (h!=BAD) {
        Byte data[]={'I','M',40,(Byte)r->before.mode};
        if (!store(h,data,sizeof(data))) { CloseHandle(h); return BAD; }
    }
    return h;
}
static int q3(const Outcome *o) {
    return o->state==REJECTED && o->code==3 && o->bytes==7;
}
static void secondary_read(Job *j,ImsStatus *s) {
    if (!q3(&s->manager)) return;
    s->windows=ims_windows_mode();
    event(j->log,"dm7",s->windows);
    if (s->windows<=1) s->mode=s->windows;
}
static int readable(const Outcome *o) { return o->state==ACCEPTED || q3(o); }

/* Choose the same action on inspection and immediately before the SET.
 * Rejected or absent reads cannot establish a prior test-mode value. */
static U32 eligible(Registration *r,const ImsStatus *s) {
    r->gate=L"IMSA";
    if (!readable(&s->registration) || !readable(&s->service)) return INSPECT;
    r->gate=L"local record";
    if (!local_report_ok()) return INSPECT;
    if (r->receipt==CAN_RESTORE && s->mode==0) return RESTORE;
    r->gate=L"prior attempt";
    if (r->receipt!=FRESH) return INSPECT;
    r->gate=L"IMS active";
    if (s->registered==1 || (s->state!=UNKNOWN && s->state!=0) ||
        (s->voice!=UNKNOWN && s->voice!=0) || s->domain==1) return INSPECT;
    r->gate=L"test mode off";
    if (s->mode==0) return INSPECT;
    r->gate=L"mode unknown";
#if STATUS_PROBE == 41
    /* The one case measured on the RM-892. Require it again after the
     * explicit warning. No general fallback for failed or partial reads. */
    if (s->mode==UNKNOWN && q3(&s->manager) && s->windows==DM_FAILURE &&
        q3(&s->registration) && q3(&s->service) && s->domain==3 && s->support==1)
        return TRY_ONCE;
#endif
    return s->mode==1 ? REGISTER : INSPECT;
}
static int current(const Registration *r) {
    return GetTickCount()-r->stamp<=7000 &&
           !__atomic_load_n(&r->hidden,__ATOMIC_ACQUIRE);
}

static void attempt(Job *j,const Wide *folder,ImsStatus *s,void *h) {
    Registration *r=j->r;
    U32 action=eligible(r,s);
    if (!action) return;
    if (!r->approved) {
        r->offer=action; r->gate=L"review"; return;
    }
    r->gate=L"changed";
    if (action!=r->approved || action!=r->offer || s->mode!=r->before.mode ||
        s->windows!=r->before.windows || s->manager.state!=r->before.manager.state ||
        s->manager.code!=r->before.manager.code || r->attempted) return;
    r->gate=L"confirm again";
    if (!current(r)) return;
    r->gate=L"local record";
    event(j->log,"consent",action);
    if (!local_report_ok()) return;
    Handle record=reserve(folder,r);
    if (record==BAD) return;
    r->gate=L"interrupted";
    if (current(r)) {
        r->attempted=1;
        r->gate=L"sent";
        request(j,h,SET_MODE,&r->change,s);
        if (r->change.state==ACCEPTED) {
            Byte ack='A';
            r->ack_saved=store(record,&ack,1);
        }
        event(j->log,"ms",r->write_ms);
    }
    if (!CloseHandle(record)) r->ack_saved=0;
}

static void check(Job *j,const Wide *folder) {
    Registration *r=j->r;
    ImsStatus *s=r->approved ? &r->after : &r->before;
    r->gate=L"IMSA";
    if (!status(j,s)) return;
    r->gate=L"NAS domain";
    if (!once(j,&nas,DOMAIN,&s->system,s)) return;
    r->gate=L"LTE attach";
    if (!once(j,&nas,ATTACHED,&r->attach,s)) return;
    r->gate=L"call list";
    if (!once(j,&voice,IDLE,&r->idle,s)) return;
    r->gate=L"manager";
    void *h=connect(j,&ims);
    if (!h) return;
    request(j,h,MODE,&s->manager,s);
    secondary_read(j,s);
    event(j->log,"mode",(S32)s->mode);
    r->receipt=history(folder);
    attempt(j,folder,s,h);
    disconnect(j,h);
}

static void observe(Job *j) {
    Registration *r=j->r;
    ImsStatus *s=&r->after;
    U32 start=GetTickCount(),hits=0;
    /* Re-read after rejection too. Only an acknowledgement or an uncertain
     * SET outcome warrants the longer observation. No repeat SET. */
    int rejected=r->change.state==REJECTED;
    for (U32 i=0;i<12;++i) {
        if (i) {
            if (GetTickCount()-start>=22000) break;
            Sleep(2000);
            if (GetTickCount()-start>=26000) break;
        }
        if (!status(j,s)) break;
        ++r->checks;
        r->saw_reg|=ims_active(s);
        r->saw_voice|=ims_voice(s);
        if (s->failure!=UNKNOWN && s->failure) r->last_error=s->failure;
        hits=ims_voice(s) ? hits+1 : 0;
        if (rejected || hits>=2 || (r->approved==RESTORE && s->registered==0) ||
            !readable(&s->registration) || !readable(&s->service)) break;
    }
    if (r->opened==r->released) {
        once(j,&ims,MODE,&s->manager,s);
        if (r->opened==r->released) secondary_read(j,s);
        if (r->opened==r->released) once(j,&nas,DOMAIN,&s->system,s);
    }
    r->elapsed=GetTickCount()-start;
    event(j->log,"readback",(S32)s->mode);
    event(j->log,"elapsed",r->elapsed);
}

U32 ims_run(const Client *api,Log log,const Wide *folder,Registration *r) {
    Job j={api,r,log};
    if (r->attempted || (r->approved && r->approved!=r->offer)) return 4;
    if (!r->approved) {
        reset(&r->before); reset(&r->after);
        r->roaming=r->last_error=UNKNOWN;
    }
    check(&j,folder);
    if (r->attempted) {
        reset(&r->after);
        if (r->opened==r->released) observe(&j);
    }
    event(log,"sent",r->attempted);
    event(log,"released",r->released);
    event(log,"opened",r->opened);
    if (r->opened!=r->released) {
        r->offer=0; r->gate=L"release"; return 4;
    }
    if (!r->attempted) return !r->approved && ims_active(&r->before) ? 0 : 1;
    if (r->change.state==REJECTED) return 2;
    if (r->change.state!=ACCEPTED || !r->ack_saved) return 4;
    if (r->approved==RESTORE) return r->after.mode==1 ? 5 : 4;
    if (r->after.mode==1) return 4;
    return ims_active(&r->after) ? 0 : 3;
}
