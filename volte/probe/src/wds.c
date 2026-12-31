#include "platform.h"

static const Service wds={4,1,1,MAX_REPLY,{0}};

U32 read_wds(const Client *api,Log log,Wds *s,ReadBatch batch,void *data) {
    Endpoint endpoints[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0;
    s->lookup=api->list(&wds,endpoints,&n,&found);
    event(log,"wds_lookup",s->lookup);
    if (s->lookup || !n || n>MAX_ENDPOINTS || n>found) return 12;
    for (U32 i=0;i<n;++i) {
        void *h=0;
        S32 rc=api->open(endpoints+i,&wds,0,0,0,&h);
        if (rc || !h) {
            s->open_error=rc ? rc : -1;
            event(log,"open_failed",s->open_error);
            continue;
        }
        s->opened=1;
        s->transport=endpoints[i].transport;
        s->instance=endpoints[i].instance;
        event(log,"transport",(S32)s->transport);
        event(log,"instance",(S32)s->instance);
        U32 failed=batch(api,h,log,data);
        s->release_error=api->release(h);
        event(log,"release",s->release_error);
        return failed || s->release_error;
    }
    return 13;
}
