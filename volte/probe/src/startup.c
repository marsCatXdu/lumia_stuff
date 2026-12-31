/* 0.19. Two private clients, no host service, bearer or configuration writes. */
#include "platform.h"

static const Service services[2]={{4,1,0x12,MAX_REPLY,{0}},{4,1,0x21,MAX_REPLY,{0}}};
static U32 counts[3], started;

/* The indication may contain user settings. Only inspect the ID and the
 * static per-service context, even for a callback racing client release. */
static void observe(void *h,U32 id,void *body,U32 n,void *ctx) {
    (void)h; (void)body; (void)n;
    if (ctx==counts && id==0x2e)
        (void)__atomic_fetch_add(&counts[0],1u,__ATOMIC_RELEASE);
    if (ctx==counts+1 && (id==0x24 || id==0x25))
        (void)__atomic_fetch_add(&counts[id-0x23],1u,__ATOMIC_RELEASE);
}

static int answered(const Outcome *o) {
    return o->state==ACCEPTED || o->state==REJECTED;
}

static int read_status(const Client *api,void **clients,Startup *s,U32 phase) {
    Snapshot *p=s->samples+phase;
    get_manager(api,clients[0],s->manager+phase,s->mode+phase);
    for (U32 i=0;i<2;++i) status_get(api,clients[1],p,i);
    return answered(s->manager+phase) && answered(p->result) && answered(p->result+1);
}

static int compare(const Client *api,void **clients,Startup *s) {
    if (!read_status(api,clients,s,0)) return 0;
    for (U32 i=0;i<2;++i) {
        notifications(api,clients[i],s->on+i,i,1);
        if (!answered(s->on+i)) return 0;
    }
    if (s->on[0].state==ACCEPTED || s->on[1].state==ACCEPTED) {
        Sleep(2000);
        s->waited=2;
    }
    return read_status(api,clients,s,1);
}

static void report(Log log,const Outcome *o) {
    event(log,"state",o->state);
    if (o->state==TRANSPORT || o->state==REJECTED) event(log,"code",o->code);
}

U32 probe_startup(const Client *api,Log log,Startup *s) {
    if (started) return 1;
    started=1;
    void *clients[2]={0};
    for (U32 i=0;i<2;++i) {
        Snapshot *p=s->samples+i;
        p->registered=p->registration=p->voice=p->rat=s->mode[i]=UNKNOWN;
        s->connect[i]=open_ipc(api,services+i,observe,counts+i,clients+i);
        s->opened[i]=!s->connect[i];
    }
    int ok=s->opened[0] && s->opened[1] && compare(api,clients,s);
    /* Undo accepted or uncertain subscriptions, including timed-out ON.
     * Work backwards. Never let one cleanup error prevent the other. */
    for (U32 i=2;i--;) {
        if (!s->opened[i]) continue;
        if (s->on[i].state!=SKIPPED && s->on[i].state!=REJECTED) {
            notifications(api,clients[i],s->off+i,i,0);
            if (s->off[i].state!=ACCEPTED) ok=0;
        }
    }
    for (U32 i=0;i<2;++i) {
        if (!s->opened[i]) continue;
        s->release[i]=api->release(clients[i]);
        if (s->release[i]) ok=0;
    }
    for (U32 i=0;i<3;++i) s->count[i]=__atomic_load_n(&counts[i],__ATOMIC_ACQUIRE);
    for (U32 i=0;i<2;++i) {
        log(i ? "IMSA" : "IMS");
        event(log,"connect",s->connect[i]);
        log("on"); report(log,s->on+i);
        log("off"); report(log,s->off+i);
        if (s->opened[i]) event(log,"release",s->release[i]);
        log(i ? "post 26,20,21" : "pre 26,20,21");
        report(log,s->manager+i);
        if (s->mode[i]!=UNKNOWN) event(log,"test_mode",s->mode[i]);
        report(log,s->samples[i].result);
        report(log,s->samples[i].result+1);
    }
    event(log,"settings_events",s->count[0]);
    event(log,"service_events",s->count[1]);
    event(log,"events_25",s->count[2]);
    return !ok;
}
