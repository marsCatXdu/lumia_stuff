#ifndef LUMIA_PROFILE_GUARD_H
#define LUMIA_PROFILE_GUARD_H
/* Both foreground profile trials define Trial with api, log, win and s.
 * Keep the endpoint, serving-link and default-route checks identical. */
static const Service nas={4,1,3,MAX_REPLY,{0}},voice={4,2,9,MAX_REPLY,{0}};
static const Service wds={4,1,1,MAX_REPLY,{0}};
static void zero(void *ptr,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)ptr)[i]=0;
}
static U32 le16(const Byte *p) { return p[0] | (U32)p[1]<<8; }
static U32 le32(const Byte *p) { return le16(p) | le16(p+2)<<16; }
static int equal(const Byte *a,const Byte *b,U32 n) {
    for (U32 k=0;k<n;++k) if (a[k]!=b[k]) return 0;
    return 1;
}
static int member(const Slots *s,U32 i) {
    return i<255 && (s->bits[i>>5]&(1u<<(i&31)))!=0;
}

/* Count entries, including inactive ones. Never equate a multi-row reply
 * with lack of LTE. Refuse any active 3GPP2 technology in either view. */
static int rows(DataRows *r,const Byte *p,U32 n) {
    if (n<2 || *p>1 || p[1]>16 || n!=2u+9u*p[1]) return 0;
    r->count=p[1];
    for (U32 i=0;i<p[1];++i) {
        const Byte *row=p+2+9*i;
        U32 rat=le32(row+1);
        if (*row>1) return 0;
        if (!rat || rat==0x8000) continue;
        if (*row) ++r->other;
        else if (rat&0x20) ++r->lte;
    }
    return 1;
}

static void *open_client(Trial *t,const Service *svc,U32 k) {
    Endpoint ep[MAX_ENDPOINTS];
    U32 n=MAX_ENDPOINTS,found=0;
    if (t->api->list(svc,ep,&n,&found) || !n || n>MAX_ENDPOINTS || n!=found)
        return 0;
    const Endpoint *target=0;
    for (U32 i=0;i<n;++i) {
        if (!ep[i].transport) continue;
        if (ep[i].instance!=16+k && ep[i].transport!=1+k) continue;
        if (target || ep[i].instance!=16+k || ep[i].transport!=1+k ||
            ep[i].version!=svc->major) return 0;
        target=ep+i;
    }
    void *h=0;
    if (!target || t->api->open(target,svc,0,0,0,&h) || !h) return 0;
    ++t->s->opened;
    return h;
}
static int release(Trial *t,void *h) {
    S32 rc=t->api->release(h);
    event(t->log,"release",rc);
    if (!rc) ++t->s->closed;
    return !rc;
}
static int baseline(Trial *t) {
    Links links;
    zero(&links,sizeof(links));
    int rc=read_links(t->api,t->log,&links);
    t->s->opened+=links.opened;
    t->s->closed+=links.opened-(links.release_fail!=0);
    if (rc || links.matched!=4 || links.opened!=4 || links.release_fail) return 0;
    for (U32 i=0;i<4;++i) {
        const Link *l=links.channel+i;
        if (l->result[0].state!=ACCEPTED || l->link!=(i==3 ? 2u : 1u)) return 0;
    }
    const Link *p=links.channel+3;
#if STATUS_PROBE == 34
    if (!t->primary_ip) t->primary_ip=p->local4;
    if (!t->primary_ip || p->local4!=t->primary_ip) return 0;
#endif
    return p->result[1].state==ACCEPTED && p->profile==1 && p->family==4 && !p->im;
}
static int route(Trial *t,int first) {
    WindowsLinks w;
    zero(&w,sizeof(w));
#if STATUS_PROBE == 34
    w.compare[0]=t->primary_ip;
#endif
    if (read_windows_links(t->log,&w) || w.v4!=1 || w.v6 || !w.route_index ||
        !(w.route_low || w.route_high)) return 0;
#if STATUS_PROBE == 34
    if (w.match[0]!=1) return 0;
#endif
    if (first) {
        t->win.route_index=w.route_index;
        t->win.route_low=w.route_low;
        t->win.route_high=w.route_high;
    }
    return w.route_index==t->win.route_index && w.route_low==t->win.route_low &&
           w.route_high==t->win.route_high;
}
static int same(const Slots *a,const Slots *b) {
    return a->count==b->count &&
           equal((const Byte *)a->bits,(const Byte *)b->bits,sizeof(a->bits));
}
#endif
