/* Single foreground connection trial. The only mutation targets are a new
 * profile requested as nonpersistent and our own WDS client's session.
 * Stop and remove have separate ownership checks. No automatic retry. */
#include "platform.h"

static const Service nas={4,1,3,MAX_REPLY,{0}};
static const Service voice={4,2,9,MAX_REPLY,{0}};
static const Service wds={4,1,1,MAX_REPLY,{0}};

typedef struct {
    const Client *api;
    Log log;
    Session *s;
    void *trial;
    Ticket ticket;
    Answer a;
    Endpoint target[MAX_ENDPOINTS], other[MAX_ENDPOINTS];
} Job;

static void clear_record(void *p,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}

static void *open_pair(Job *j,const Service *svc,U32 i,Endpoint *records) {
    U32 n=MAX_ENDPOINTS,total=0;
    S32 rc=j->api->list(svc,records,&n,&total);
    if (rc || !n || n>MAX_ENDPOINTS || n!=total) return 0;
    const Endpoint *one=0;
    for (U32 k=0;k<n;++k) {
        const Endpoint *e=records+k;
        if (!e->transport) continue;
        if (e->instance!=FIRST_MBB+i && e->transport!=i+1) continue;
        if (one || e->instance!=FIRST_MBB+i || e->transport!=i+1 ||
            e->version!=svc->major) return 0;
        one=e;
    }
    if (!one) return 0;
    void *h=0;
    rc=j->api->open(one,svc,0,0,0,&h);
    event(j->log,"service",(S32)svc->id);
    event(j->log,"instance",(S32)(FIRST_MBB+i));
    event(j->log,"open",rc);
    if (rc || !h) return 0;
    ++j->s->opened;
    return h;
}

static int close_client(Job *j,void *h) {
    S32 rc=j->api->release(h);
    event(j->log,"release",rc);
    if (!rc) ++j->s->released;
    return !rc;
}

static int request(Job *j,enum Operation op) {
    session_request(j->api,j->trial,j->log,op,&j->ticket,&j->a);
    return j->a.result.state==ACCEPTED;
}

/* Reject missing, ambiguous or roaming network state and a nonempty
 * voice call list. These controls never read out any identities. */
static int ready(Job *j,const Service *svc,enum Operation op) {
    void *h=open_pair(j,svc,0,j->other);
    if (!h) return 0;
    session_request(j->api,h,j->log,op,&j->ticket,&j->a);
    j->s->last=j->a.result;
    return close_client(j,h) && j->a.result.state==ACCEPTED &&
           (op==HOME ? j->a.home : j->a.idle);
}

static int primary(const Link *r) {
    return r->result[0].state==ACCEPTED && r->link==2 &&
           r->result[1].state==ACCEPTED && r->profile==1 && r->family==4 &&
           r->im==0;
}

static int baseline(const Links *links) {
    if (links->matched!=4 || links->opened!=4 || links->release_fail) return 0;
    for (U32 i=0;i<3;++i)
        if (links->channel[i].result[0].state!=ACCEPTED ||
            links->channel[i].link!=1) return 0;
    return primary(links->channel+3);
}

static int check_primary(Job *j) {
    Link now; clear_record(&now,sizeof(now));
    void *h=open_pair(j,&wds,3,j->other);
    if (!h) return 0;
    int read=session_link(j->api,h,j->log,&now,1);
    return close_client(j,h) && read && primary(&now);
}

static int default4(const WindowsLinks *w) {
    return w->v4==1 && !w->v6 && w->route_index && (w->route_low || w->route_high);
}

static int matches_route(Job *j,WindowsLinks *now) {
    const WindowsLinks *base=&j->s->win;
    return !read_windows_links(j->log,now) && default4(now) &&
           base->route_index==now->route_index && base->route_low==now->route_low &&
           base->route_high==now->route_high;
}

static int same_route(Job *j) {
    WindowsLinks now; clear_record(&now,sizeof(now));
    return matches_route(j,&now);
}

static int down(Job *j,U32 count) {
    for (U32 k=0;k<count;++k) {
        Link state; clear_record(&state,sizeof(state));
        if (k) Sleep(300);
        if (!session_link(j->api,j->trial,j->log,&state,0)) {
            j->s->last=state.result[0];
            return 0;
        }
        if (state.link==1) return 1;
    }
    return 0;
}

/* The trial client sees its selected family. Since 0.26 explicitly check
 * IPv6 on a separate read client. Never switch the trial client itself.
 * Older versions used a fresh default client alongside the IPv6 trial. */
static int other_down(Job *j) {
    Link state; clear_record(&state,sizeof(state));
    void *h=open_pair(j,&wds,0,j->other);
    if (!h) return 0;
#if STATUS_PROBE >= 26
    session_request(j->api,h,j->log,CHECK_V6,&j->ticket,&j->a);
    if (j->a.result.state!=ACCEPTED) {
        j->s->last=j->a.result;
        close_client(j,h);
        return 0;
    }
#endif
    int ok=session_link(j->api,h,j->log,&state,0);
    if (!ok) j->s->last=state.result[0];
    return close_client(j,h) && ok && state.link==1;
}

static int checked_slot(Job *j) {
    if (!request(j,INVENTORY) || !j->a.list) return 0;
    return request(j,VERIFY_TEMP) && j->a.owned;
}

static void read_trial(Job *j) {
    Session *s=j->s;
    session_link(j->api,j->trial,j->log,&s->live,2);
    event(j->log,"live_link",(S32)s->live.link);
    if (s->live.result[1].state==ACCEPTED) {
        const Link *r=&s->live;
        event(j->log,"slot",(S32)r->profile);
        event(j->log,"family",(S32)r->family);
        event(j->log,"apn_ims",(S32)r->apn_ims);
        event(j->log,TRIAL_FAMILY==4 ? "has_v4" : "has_v6",(S32)r->address);
        event(j->log,"im",(S32)r->im);
        event(j->log,"pco",(S32)r->proxy.pco);
        event(j->log,"proxy4",(S32)r->proxy.v4);
        event(j->log,"proxy6",(S32)r->proxy.v6);
        event(j->log,"names",(S32)r->proxy.names);
    }
}

#if STATUS_PROBE >= 27
/* Match against the existing path as a positive control. Missing local
 * address evidence is inconclusive and must never obstruct Stop. */
static void compare_live(Job *j,Sample *sample) {
    Session *s=j->s;
    WindowsLinks now; clear_record(&now,sizeof(now));
    Link main; clear_record(&main,sizeof(main));
    void *h=open_pair(j,&wds,3,j->other);
    int ok=0;
    if (h) {
        int read=session_link(j->api,h,j->log,&main,3);
        ok=close_client(j,h) && read && primary(&main);
    }
    if (!ok) s->base=0;
    now.compare[0]=ok ? main.local4 : 0;
    now.compare[1]=s->live.local4;
    clear_record(&main,sizeof(main));
    clear_record(&s->live.local4,sizeof(U32));
    sample->equal=now.compare[0] ? now.compare[0]==now.compare[1] : UNKNOWN;
    if (!matches_route(j,&now)) s->route=0;
    sample->main_match=now.match[0];
    sample->trial_match=now.match[1];
    event(j->log,"same_ip",(S32)sample->equal);
    event(j->log,"win_main",(S32)sample->main_match);
    event(j->log,"win_trial",(S32)sample->trial_match);
}

static void live_status(Job *j) {
    static const Service imsa={4,1,0x21,MAX_REPLY,{0}};
    Snapshot *v=&j->s->imsa;
    void *h=open_pair(j,&imsa,0,j->other);
    if (!h) return;
    for (U32 k=0;k<2;++k) {
        status_get(j->api,h,v,k);
        event(j->log,"imsa_state",v->result[k].state);
        if (v->result[k].state==REJECTED) event(j->log,"imsa_q",v->result[k].code);
        else if (v->result[k].state!=ACCEPTED) break;
    }
    close_client(j,h);
    event(j->log,"registered",(S32)v->registered);
    event(j->log,"registration",(S32)v->registration);
    event(j->log,"voice",(S32)v->voice);
}

/* One owned handle. Space the reads from Start completion, including the
 * cost of the previous queries. Skip further sampling if we fall behind. */
static void observe(Job *j) {
    static const U32 due[SAMPLES]={0,1000,4000};
    Session *s=j->s;
    U32 begin=GetTickCount();
    s->imsa.registered=s->imsa.registration=s->imsa.voice=s->imsa.rat=UNKNOWN;
    for (U32 k=0;k<SAMPLES;++k) {
        if (k) {
            U32 age=GetTickCount()-begin;
            if (age<due[k]) Sleep(due[k]-age);
            if (GetTickCount()-begin>6000) return;
        }
        Link *r=&s->live;
        clear_record(r,sizeof(*r));
        read_trial(j);
        s->read_ms=GetTickCount()-begin;
        event(j->log,"read_ms",(S32)s->read_ms);
        if (r->result[1].state!=ACCEPTED || r->link!=2 || r->profile!=s->slot ||
            r->family!=4 || r->apn_ims!=1 || r->address!=1) {
            clear_record(&r->local4,sizeof(U32));
            return;
        }
        Sample *v=&s->samples[k];
        v->proxy=r->proxy;
        v->im=r->im;
        compare_live(j,v);
        ++s->observed;
        if (!s->base || !s->route || GetTickCount()-begin>6000) return;
    }
    live_status(j);
}
#endif

static void after_start(Job *j) {
    Session *s=j->s;
    /* Never return early between receiving the scoped handle and Stop.
     * A malformed runtime reply still requires teardown on this client. */
    j->ticket.handle=j->a.handle;
#if STATUS_PROBE >= 27
    observe(j);
#else
    read_trial(j);
    if (!same_route(j)) s->route=0;
    if (!check_primary(j)) s->base=0;
#endif
    int stopped=request(j,STOP_OWN);
    s->stop=j->a.result;
    j->ticket.handle=0;
    s->down=down(j,4);
    if (stopped && s->down) s->pending=0;
}

#if STATUS_PROBE >= 25
/* Diagnostic only. No command clears a timer. Treat unsupported queries
 * and omitted optional data as unknown, never as proof of no backoff. */
static int limits(Job *j,U32 post) {
    Throttle *v=&j->s->limits[post];
    int ok=request(j,THROTTLE);
    v->result=j->a.result; v->limited=j->a.limited;
    event(j->log,post ? "limit_after" : "limit_before",(S32)v->limited);
#if STATUS_PROBE >= 26
    /* The 0.25 handset run supplied the list. Require it before creation. */
    return ok && v->limited==0;
#else
    if (ok) return v->limited!=1;
    return v->result.state==REJECTED && (v->result.code==71 || v->result.code==94);
#endif
}
#endif

static void run_once(Job *j) {
    Session *s=j->s;
    s->gate=TRIAL_FAMILY==4 ? L"IPv4 client" : L"IPv6 client";
    if (!request(j,TRIAL_CLIENT)) { s->last=j->a.result; return; }
    s->gate=TRIAL_FAMILY==4 ? L"v4 busy" : L"v6 busy";
    if (!down(j,1)) return;
#if STATUS_PROBE >= 26
    s->gate=L"v6 guard";
    if (!other_down(j)) return;
#endif
    s->gate=L"slots";
    if (!request(j,INVENTORY) || !j->a.list) { s->last=j->a.result; return; }
#if STATUS_PROBE >= 25
    s->gate=L"backoff";
    if (!limits(j,0)) return;
#endif
    s->gate=L"create";
    int created=request(j,CREATE_TEMP);
    s->create=j->a.result;
    if (!created) {
        if (s->create.state!=REJECTED) s->issue=1;
        return;
    }
    s->slot=j->ticket.slot=j->a.slot;
    s->issue=1;
    event(j->log,"new_slot",(S32)s->slot);
    s->gate=L"owner";
    if (!checked_slot(j)) { s->last=j->a.result; return; }
    s->gate=L"flags";
    s->verified=j->a.flags;
    if (!s->verified) return;
    s->gate=L"P1 changed";
    if (!check_primary(j)) { s->base=0; return; }
    s->gate=L"route";
    if (!same_route(j)) { s->route=0; return; }
    s->gate=L"LTE/home";
    if (!ready(j,&nas,HOME)) return;
    s->gate=L"call";
    if (!ready(j,&voice,IDLE)) return;
    s->gate=TRIAL_FAMILY==4 ? L"v4 changed" : L"v6 changed";
    if (!down(j,1)) return;
    s->gate=L"target busy";
    if (!other_down(j)) return;
    s->gate=L"recheck";
    if (!checked_slot(j) || !j->a.flags) { s->last=j->a.result; return; }
    s->gate=L"OK";
    s->attempted=1;
    s->pending=1;
    int started=request(j,START_IMS);
    s->start=j->a.result;
#if STATUS_PROBE >= 25
    s->elapsed=j->a.elapsed;
    event(j->log,"start_ms",(S32)s->elapsed);
#endif
    if (started) after_start(j);
    else if (s->start.state==REJECTED) {
        s->simple=j->a.simple; s->domain=j->a.domain; s->verbose=j->a.verbose;
        event(j->log,"reason",(S32)s->simple);
        event(j->log,"domain",(S32)s->domain);
        event(j->log,"verbose",(S32)s->verbose);
        s->down=down(j,1);
        if (s->down) {
            s->pending=0;
#if STATUS_PROBE >= 25
            /* Only after definite rejection and verified down. Never hold
             * an active handle while collecting extra diagnostics. */
            limits(j,1);
#endif
        }
    }
    /* A timeout or ambiguous reply might still complete later. Never
     * guess a handle, repeat Start, or delete a possibly active profile. */
}

static void cleanup(Job *j) {
    Session *s=j->s;
    if (s->pending || !s->slot) return;
    if (!down(j,1) || !other_down(j) || !checked_slot(j)) return;
    int removed=request(j,REMOVE_TEMP);
    s->remove=j->a.result;
    if (!removed) return;
    j->ticket.slot=0;
    if (request(j,INVENTORY) && j->a.list) {
        s->restored=1;
        s->issue=0;
    }
}

U32 try_session(const Client *api,Log log,Session *s,U32 tick) {
    static U32 consumed;
    if (consumed) return 1;
    consumed=1;
    Job job; clear_record(&job,sizeof(job));
    Job *j=&job;
    j->api=api; j->log=log; j->s=s;
    s->simple=s->domain=s->verbose=UNKNOWN;
    Byte *p=j->ticket.label;
    p[0]='L'; p[1]='Q'; p[2]='2'; p[3]='0'+STATUS_PROBE%10; p[4]='-';
    for (U32 k=0;k<8;++k) p[5+k]="0123456789abcdef"[(tick>>(28-4*k))&15];

    s->gate=L"LTE/home";
    if (!ready(j,&nas,HOME)) return 1;
    s->gate=L"call";
    if (!ready(j,&voice,IDLE)) return 1;
    s->gate=L"P1/links";
    if (read_links(api,log,&s->before) || !baseline(&s->before)) return 1;
    s->base=1;
    s->gate=L"route";
    if (read_windows_links(log,&s->win) || !default4(&s->win)) return 1;
    s->route=1;
    s->gate=L"target";
    j->trial=open_pair(j,&wds,0,j->target);
    if (!j->trial) return 1;
    run_once(j);
    cleanup(j);
    close_client(j,j->trial);
    if (s->create.state!=SKIPPED) {
        if (read_links(api,log,&s->after) || !baseline(&s->after)) s->base=0;
        if (!same_route(j)) s->route=0;
    }
    event(log,"p1",(S32)s->base);
    event(log,"route",(S32)s->route);
    event(log,"pending",(S32)s->pending);
    event(log,"profile_uncertain",(S32)s->issue);
    if (s->issue || s->pending || s->released!=s->opened ||
        s->after.release_fail || !s->route || !s->base) return 4;
    if (!s->attempted) return 1;
    if (s->start.state==REJECTED) return 2;
#if STATUS_PROBE >= 27
    if (s->observed!=SAMPLES) return 3;
#endif
    const Link *r=&s->live;
    if (r->result[1].state!=ACCEPTED || r->link!=2 || r->profile!=s->slot ||
        r->family!=TRIAL_FAMILY || r->apn_ims!=1 || r->address!=1 || r->im!=1 ||
#if STATUS_PROBE >= 26
        r->proxy.pco!=1 || !r->proxy.v4 || r->proxy.v4==UNKNOWN) return 3;
#else
        r->proxy.pco!=1 || !r->proxy.v6 || r->proxy.v6==UNKNOWN) return 3;
#endif
    return 0;
}
