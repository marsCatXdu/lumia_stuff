/* Compare two QMUX routes selected by WDS. No IPC fallback, subscriptions,
 * binding, session changes or arbitrary requests. All service reads are GETs. */
#include "platform.h"

static const Service services[]={
    {4,1,0x12,MAX_REPLY,{0}}, /* IMS settings */
    {4,1,0x21,MAX_REPLY,{0}}, /* IMS application */
    {4,1,5,MAX_REPLY,{0}}     /* messaging */
};

/* Require one connected channel and three disconnected controls. */
static U32 connected(const Links *s) {
    U32 found=UNKNOWN;
    for (U32 i=0;i<MBB_COUNT;++i) {
        const Link *r=s->channel+i;
        if (r->result[0].state!=ACCEPTED) return UNKNOWN;
        if (r->link==1) continue;
        if (r->link!=2 || found!=UNKNOWN) return UNKNOWN;
        found=i;
    }
    return found;
}

static S32 open_route(const Client *api,const Service *svc,U32 index,void **h) {
    static Endpoint records[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,total=0;
    S32 rc=api->list(svc,records,&n,&total);
    if (rc) return rc;
    if (!n || n!=total || n>MAX_ENDPOINTS) return -100;
    const Endpoint *match=0;
    for (U32 j=0;j<n;++j) {
        const Endpoint *e=records+j;
        if (!e->transport) continue;
        if (e->instance!=FIRST_MBB+index && e->transport!=index+1) continue;
        if (match || e->transport!=index+1 || e->instance!=FIRST_MBB+index ||
            e->version!=svc->major) return -101;
        match=e;
    }
    if (!match) return -102;
    rc=api->open(match,svc,0,0,0,h);
    return !rc && !*h ? -103 : rc;
}

static int answered(Log log,const Outcome *o) {
    event(log,"state",(S32)o->state);
    if (o->state==REJECTED || o->state==TRANSPORT) event(log,"code",o->code);
    return o->state==ACCEPTED || o->state==REJECTED;
}

static int sample(const Client *api,Log log,Side *p,U32 kind,void *h) {
    if (kind==0) {
        status_flag(api,h,p->ims,&p->test,0);
        if (!answered(log,p->ims)) return 0;
        status_flag(api,h,p->ims+1,&p->volte,1);
        event(log,"test_mode",(S32)p->test);
        event(log,"volte",(S32)p->volte);
        return answered(log,p->ims+1);
    }
    if (kind==1) {
        Snapshot *s=&p->imsa;
        for (U32 j=0;j<2;++j) {
            status_get(api,h,s,j);
            if (!answered(log,s->result+j)) return 0;
        }
        event(log,"registered",(S32)s->registered);
        event(log,"registration",(S32)s->registration);
        event(log,"voice",(S32)s->voice);
        event(log,"rat",(S32)s->rat);
        return 1;
    }
    status_flag(api,h,&p->sms,&p->registered,2);
    event(log,"sms_registered",(S32)p->registered);
    return answered(log,&p->sms);
}

static U32 check_end(const Active *s) {
    U32 i=s->side[0].index;
    for (U32 j=0;j<MBB_COUNT;++j) {
        const Link *r=s->end.channel+j;
        if (r->result[0].state!=ACCEPTED) return INCOMPLETE;
        if (r->link!=s->start.channel[j].link) return CHANGED;
    }
    const Link *a=s->start.channel+i,*b=s->end.channel+i;
    if (a->result[1].state!=ACCEPTED || b->result[1].state!=ACCEPTED ||
        a->profile==UNKNOWN || b->profile==UNKNOWN ||
        a->family==UNKNOWN || b->family==UNKNOWN) return INCOMPLETE;
    if (a->profile!=b->profile || a->family!=b->family || a->im!=b->im ||
        a->proxy.pco!=b->proxy.pco || a->proxy.v4!=b->proxy.v4 ||
        a->proxy.v6!=b->proxy.v6 || a->proxy.names!=b->proxy.names) return CHANGED;
    return SAME;
}

U32 compare_active(const Client *api,Log log,Active *s) {
    log("begin_wds");
    U32 rc=read_links(api,log,&s->start);
    if (rc) return rc;
    U32 i=connected(&s->start);
    if (i==UNKNOWN) return 1;
    s->paired=1;
    s->side[0].index=i;
    s->side[1].index=i==0 ? 1 : 0;
    for (U32 k=0;k<2;++k) {
        Side *p=s->side+k;
        p->test=p->volte=p->registered=UNKNOWN;
        p->imsa.registered=p->imsa.registration=p->imsa.voice=p->imsa.rat=UNKNOWN;
    }
    U32 failed=0;
    for (U32 kind=0;kind<3;++kind) {
        const Service *svc=services+kind;
        event(log,"service",(S32)svc->id);
        for (U32 k=0;k<2;++k) {
            Side *p=s->side+k;
            void *h=0;
            event(log,"instance",(S32)(FIRST_MBB+p->index));
            p->error[kind]=open_route(api,svc,p->index,&h);
            event(log,"open",p->error[kind]);
            if (p->error[kind]) { failed=1; continue; }
            ++s->opened;
            int complete=sample(api,log,p,kind,h);
            s->release_fail=api->release(h);
            event(log,"release",s->release_fail);
            if (s->release_fail || !complete) return 1;
        }
    }
    log("end_wds");
    rc=read_links(api,log,&s->end);
    s->checked=rc ? INCOMPLETE : check_end(s);
    event(log,"comparison",(S32)s->checked);
    return failed || s->checked!=SAME;
}
