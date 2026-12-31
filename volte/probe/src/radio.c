/* Fixed QMI read plans. Only versions 0.13 through 0.15 use Windows RIL. */
#include "platform.h"

#if STATUS_PROBE != 16
typedef void (*Result)(Handle,U32,void *,const Byte *,U32,void *);
typedef void (*Notify)(Handle,U32,const Byte *,U32,void *);
typedef struct {
    U32 (*init)(U32,Result,Notify,U32 *,U32,void *,Wide *,Handle *);
    U32 (*close)(Handle);
    U32 (*equipment)(Handle,void *);
#if STATUS_PROBE >= 14
    U32 (*card)(Handle,void *,U32);
#else
    U32 (*dm)(Handle,void *,U32,U32);
#endif
#if STATUS_PROBE != 15
    U32 (*status)(Handle,void *,U32);
#endif
} Api;

/* One shot per process. Distinct lifetime-stable contexts, including the
 * one optional startup retry. A callback cannot overwrite a published result
 * or touch the worker stack, UI, log or a subsequent request. */
typedef struct {
    U32 phase, kind;
    Handle handle;
    Readback reply;
} Slot;
static Slot slots[RIL_COUNT+1];
static U32 cookie;
enum { IDLE, WAITING, COPYING, DONE };
static int claim(Slot *s,U32 next) {
    U32 old=WAITING;
    return __atomic_compare_exchange_n(&s->phase,&old,next,0,__ATOMIC_ACQ_REL,__ATOMIC_ACQUIRE);
}
static U32 le16(const Byte *b) { return b[0] | ((U32)b[1]<<8); }
static U32 le32(const Byte *b) { return le16(b) | (le16(b+2)<<16); }

static void result(Handle h,U32 code,void *context,const Byte *p,U32 n,void *user) {
    if (user!=&cookie || !h) return;
    Slot *s=0;
    for (U32 i=0;i<=RIL_COUNT;++i) if (context==&slots[i]) s=&slots[i];
    if (!s || __atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)!=WAITING ||
        s->handle!=h || !claim(s,COPYING)) return;
    Readback *out=&s->reply;
    out->value=UNKNOWN;
    out->state=BAD_REPLY;
    out->code=code;
    out->bytes=n;
    if (code==2 && p && n==16 && le32(p)==16) {
        out->state=RESULT_ERR;
        out->code=le32(p+8); /* HRESULT only. Ignore any network cause. */
    } else if (code==1 && p && n>=4) {
        if (s->kind==EQUIPMENT) {
            out->state=SUCCESS; /* Liveness only. Discard the entire payload. */
#if STATUS_PROBE != 15
        } else if (s->kind==IMS_STATUS) {
            if ((n==24 || n==536 || n==540) && le32(p)==n) {
                if (le32(p+4)&4) out->value=le32(p+16);
                out->state=SUCCESS;
            }
#endif
#if STATUS_PROBE >= 14
        } else if (s->kind==CARD_INFO && windows_card(&out->apps,p,n)) {
            out->state=SUCCESS;
#else
        } else if (n==528 && le32(p)==528) {
            if (s->kind!=DM_VOICE) out->state=SUCCESS;
            else if (le32(p+4)==1 && le32(p+8)<=1) {
                out->value=le32(p+8);
                out->state=SUCCESS;
            }
#endif
        }
    }
    __atomic_store_n(&s->phase,DONE,__ATOMIC_RELEASE);
}
static void ignore(Handle h,U32 code,const Byte *p,U32 n,void *user) {
    (void)h; (void)code; (void)p; (void)n; (void)user;
}

static void read_one(const Api *a,Handle h,U32 index,U32 kind,Readback *out,U32 *budget) {
    Slot *s=&slots[index];
    s->kind=kind;
    s->handle=h;
    __atomic_store_n(&s->phase,WAITING,__ATOMIC_RELEASE);
    U32 rc;
    if (kind==EQUIPMENT) rc=a->equipment(h,s);
#if STATUS_PROBE != 15
    else if (kind==IMS_STATUS) rc=a->status(h,s,0);
#endif
#if STATUS_PROBE >= 14
    else rc=a->card(h,s,0);
#else
    else {
        static const U32 items[RIL_COUNT]={0,25,1,4,0};
        rc=a->dm(h,s,0,items[kind]);
    }
#endif
    if (rc) {
        claim(s,IDLE);
        out->state=SUBMIT_ERR; out->code=rc;
        return;
    }
    for (U32 i=0;i<100 && *budget;++i) {
        if (__atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)==DONE) break;
        Sleep(25);
        --*budget;
    }
    if (__atomic_load_n(&s->phase,__ATOMIC_ACQUIRE)==DONE) {
        out->state=s->reply.state; out->code=s->reply.code;
        out->value=s->reply.value; out->bytes=s->reply.bytes;
#if STATUS_PROBE >= 14
        if (kind==CARD_INFO && out->state==SUCCESS) {
            out->apps.total=s->reply.apps.total;
            out->apps.usim=s->reply.apps.usim;
            out->apps.isim=s->reply.apps.isim;
            out->apps.mf=s->reply.apps.mf;
        }
#endif
    } else {
        claim(s,IDLE);
        out->state=NO_REPLY;
    }
}

static U32 load_error(Log log,Radio *r,U32 code) {
    r->start.state=LOAD_ERR; r->start.code=code;
    event(log,"proxy_error",(S32)code);
    return 1;
}
U32 read_radio(Log log,Radio *r) {
    Api a;
    Handle h=0;
    Wide path[PATH_CAP];
    static const Wide name[]=L"\\rilProxy.dll";
    static Wide caller[]=L"LumiaQmiProbe";
#if STATUS_PROBE >= 14
    unknown_card(&r->reads[CARD_INFO].apps);
#if STATUS_PROBE == 15
    r->calls=r->speaking=r->ip=r->lte=r->ip_lte=r->connected=UNKNOWN;
#else
    unknown_card(&r->modem);
    r->registered=r->reg_state=r->voice=r->rat=UNKNOWN;
#endif
#else
    r->raw_switch=UNKNOWN;
#endif
    for (U32 k=0;k<RIL_COUNT;++k) r->reads[k].value=UNKNOWN;
    U32 n=GetSystemDirectoryW(path,PATH_CAP);
    if (!n || n>PATH_CAP-sizeof(name)/sizeof(Wide))
        return load_error(log,r,n ? 122 : GetLastError());
    for (U32 i=0;i<sizeof(name)/sizeof(Wide);++i) path[n+i]=name[i];
    Handle dll=LoadLibraryExW(path,0,0);
    if (!dll) return load_error(log,r,GetLastError());
#define RESOLVE(slot,sym) do { \
    a.slot=(__typeof__(a.slot))GetProcAddress(dll,#sym); \
    if (!a.slot) { U32 err=GetLastError(); log("missing=" #sym); return load_error(log,r,err); } \
} while (0)
    RESOLVE(init,RIL_Initialize);
    RESOLVE(close,RIL_Deinitialize);
    RESOLVE(equipment,RIL_GetEquipmentState);
#if STATUS_PROBE >= 14
    RESOLVE(card,RIL_GetCardInfo);
#else
    RESOLVE(dm,RIL_GetDMProfileConfigInfo);
#endif
#if STATUS_PROBE != 15
    RESOLVE(status,RIL_GetIMSStatus);
#endif
#undef RESOLVE
    U32 rc=a.init(1,result,ignore,0,0,&cookie,caller,&h);
    r->start.code=rc;
    event(log,"radio_init",(S32)rc);
    if (rc || !h || h==BAD) {
        r->start.state=rc ? INIT_ERR : BAD_REPLY;
        return 1;
    }
    r->start.state=SUCCESS;
    Sleep(400); /* Proxy initialization starts a separate listener. */
    U32 failed=0,budget=240;
    for (U32 k=0;k<RIL_COUNT && budget;++k) {
        Readback *o=&r->reads[k];
        read_one(&a,h,k,k,o,&budget);
        if (k==EQUIPMENT && o->state==SUBMIT_ERR && o->code==0x81000050u) {
            log("radio_startup_retry");
            Sleep(750);
            read_one(&a,h,RIL_COUNT,k,o,&budget);
        }
        event(log,"read_index",(S32)k);
        event(log,"state",(S32)o->state);
        event(log,"code",(S32)o->code);
        event(log,"bytes",(S32)o->bytes);
        if (o->value!=UNKNOWN) event(log,"value",(S32)o->value);
        if (o->state!=SUCCESS) failed=1;
        if (o->state==NO_REPLY || (o->state==SUBMIT_ERR &&
            (k==EQUIPMENT || o->code==0x80070005u))) break;
    }
    r->close.code=a.close(h);
    r->close.state=r->close.code ? INIT_ERR : SUCCESS;
    event(log,"radio_close",(S32)r->close.code);
    return failed || r->close.code || r->reads[RIL_COUNT-1].state!=SUCCESS;
}

#endif
static Byte reply[MAX_REPLY];
#if STATUS_PROBE == 13
/* Only the result TLV and an optional 0/1 switch are retained. */
static void decode(Outcome *o,U32 msg,U32 *voice) {
    U32 status=UNKNOWN,error=0,flag=UNKNOWN,at=0,n=o->bytes;
    o->state=MALFORMED;
    if (n>MAX_REPLY) return;
    while (at<n) {
        if (n-at<3) return;
        U32 tag=reply[at],len=le16(reply+at+1);
        at+=3;
        if (n-at<len) return;
        if (tag==2) {
            if (len!=4 || status!=UNKNOWN) return;
            status=le16(reply+at);
            error=le16(reply+at+2);
        } else if (msg==0x37 && tag==0x13) {
            if (len!=1 || flag!=UNKNOWN || reply[at]>1) return;
            flag=reply[at];
        }
        at+=len;
    }
    if (status==1 && error) { o->state=REJECTED; o->code=(S32)error; }
    if (!status && !error) {
        o->state=ACCEPTED;
        if (msg==0x37) *voice=flag;
    }
}

#endif
static U32 batch(const Client *api,Log log,Direct *d,const Service *svc,
                 const Byte *ids,U32 count,Radio *r) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0;
    event(log,"service",(S32)svc->id);
    S32 rc=api->list(svc,ep,&n,&found);
    event(log,"lookup",rc);
    if (rc || !n || n>MAX_ENDPOINTS || n>found) return 1;
    for (U32 i=0;i<n;++i) {
        void *h=0;
        rc=api->open(ep+i,svc,0,0,0,&h);
        event(log,"open",rc);
        if (rc || !h) continue;
        d->opened=1;
        d->transport=ep[i].transport; d->instance=ep[i].instance;
        event(log,"transport",(S32)d->transport);
        event(log,"instance",(S32)d->instance);
        U32 failed=0;
        for (U32 j=0;j<count;++j) {
            Outcome *o=&d->replies[j];
#if STATUS_PROBE == 16
            field_read(api,h,r,o,svc->id,j,reply);
#else
            Byte empty=0;
            o->code=api->request(h,ids[j],&empty,0,reply,MAX_REPLY,&o->bytes,TIMEOUT_MS);
            if (o->code) o->state=TRANSPORT;
#if STATUS_PROBE == 15
            else call_reply(r,o,reply);
#elif STATUS_PROBE == 14
            else card_reply(r,o,svc->id,ids[j],reply);
#else
            else decode(o,ids[j],&r->raw_switch);
#endif
#endif
            for (U32 k=0;k<MAX_REPLY;++k) ((volatile Byte *)reply)[k]=0;
            event(log,"msg",ids[j]);
            event(log,"state",o->state);
            event(log,"code",o->code);
            if (o->state!=ACCEPTED) failed=1;
        }
        d->release=api->release(h);
        event(log,"release",d->release);
        return failed || d->release;
    }
    return 1;
}
#if STATUS_PROBE == 16
U32 direct_reads(const Client *api,Log log,Radio *r) {
    static const Service dms={4,1,2,MAX_REPLY,{0}},voice={4,2,9,MAX_REPLY,{0}};
    static const Byte rev[]={0x23},reads[]={0x41,0x1f,0x1f,0x1f};
    U32 bad=batch(api,log,&r->dms,&dms,rev,1,r);
    bad|=batch(api,log,&r->voice,&voice,reads,4,r);
    event(log,"revision_match",(S32)r->revision);
    event(log,"tty_reply",(S32)r->tty);
    event(log,"tty_selector",(S32)r->tty_selector);
    event(log,"domain_selector",(S32)r->domain_selector);
    event(log,"list_info",(S32)r->info);
    event(log,"call_type",(S32)r->type);
    event(log,"service_type",(S32)r->service);
    event(log,"audio",(S32)r->audio);
    event(log,"video",(S32)r->video);
    return bad;
}
#elif STATUS_PROBE == 15
U32 direct_reads(const Client *api,Log log,Radio *r) {
    static const Service voice={4,2,9,MAX_REPLY,{0}};
    static const Byte all[]={0x2f};
    U32 bad=batch(api,log,&r->voice,&voice,all,1,r);
    event(log,"calls",(S32)r->calls);
    event(log,"talk",(S32)r->speaking);
    event(log,"ip",(S32)r->ip);
    event(log,"lte",(S32)r->lte);
    event(log,"ip_lte",(S32)r->ip_lte);
    event(log,"talk_ip_lte",(S32)r->connected);
    return bad;
}
#elif STATUS_PROBE == 14
static void log_card(Log log,const Card *s) {
    event(log,"apps",(S32)s->total);
    event(log,"usim",(S32)s->usim);
    event(log,"isim",(S32)s->isim);
}
U32 direct_reads(const Client *api,Log log,Radio *r) {
    static const Service uim={4,1,11,MAX_REPLY,{0}},wms={4,1,5,MAX_REPLY,{0}},
                         imsa={4,1,33,MAX_REPLY,{0}};
    static const Byte card[]={0x2f},sms[]={0x48},services[]={0x20,0x21};
    log("windows");
    log_card(log,&r->reads[CARD_INFO].apps);
    U32 bad=batch(api,log,&r->uim,&uim,card,1,r);
    log_card(log,&r->modem);
    event(log,"usim_ready",(S32)r->modem.usim_ready);
    event(log,"isim_ready",(S32)r->modem.isim_ready);
    bad|=batch(api,log,&r->wms,&wms,sms,1,r);
    bad|=batch(api,log,&r->imsa,&imsa,services,2,r);
    event(log,"registered",(S32)r->registered);
    event(log,"reg_state",(S32)r->reg_state);
    event(log,"voice",(S32)r->voice);
    event(log,"rat",(S32)r->rat);
    return bad;
}
#else
U32 direct_reads(const Client *api,Log log,Radio *r) {
    static const Service ims={4,1,0x12,MAX_REPLY,{0}},wms={4,1,5,MAX_REPLY,{0}};
    static const Byte settings[]={0x25,0x27,0x37},sms[]={0x48};
    U32 bad=batch(api,log,&r->ims,&ims,settings,3,r);
    if (r->raw_switch!=UNKNOWN) event(log,"qmi_switch",(S32)r->raw_switch);
    return batch(api,log,&r->wms,&wms,sms,1,r) || bad;
}
#endif
