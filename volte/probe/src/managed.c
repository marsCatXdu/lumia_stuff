/* WP8.1 connection manager. One new named record, one exact candidate,
 * one acquire. Never update an existing config or alter selection policy. */
#include "manager.h"
#include "compare.h"
#include "config.h"
#include "cm_list.h"

typedef struct {
    U32 version;
    Wide name[64];
    Byte unused[0x318-132], type[16], tail[1000-0x328];
} Details;
_Static_assert(sizeof(Details)==1000 && __builtin_offsetof(Details,type)==0x318,
               "RM-892 details");

typedef struct {
    Manager api;
    Managed *s;
    Log log;
    Wide key[14];
    Handle session,candidate;
    U32 initialized,added,conflict;
    Config saved;
} Context;
static Context cm;

static int matches(const Wide *p) {
    for (U32 i=0;i<14;++i) {
        U32 a=p[i], b=cm.key[i];
        if (a>='A' && a<='Z') a+=32;
        if (b>='A' && b<='Z') b+=32;
        if (a!=b) return 0;
        if (!a) return 1;
    }
    return 0;
}
static int ims(const Config *c) {
    return (c->apn[0]|32)=='i' && (c->apn[1]|32)=='m' &&
           (c->apn[2]|32)=='s' && !c->apn[3];
}
static U32 config(const Wide *key,Config *c) {
    U32 size=sizeof(*c);
    clear(c,size);
    c->version=4;
    U32 rc=cm.api.config(key,c,&size);
    return rc ? rc : valid_layout(c,size) ? 0 : 13;
}
static int absent(U32 rc) { return rc==13003 || rc==13022; }

/* Reject an existing IMS configuration, an earlier test record and any
 * incomplete inventory. Never print a Windows connection name or APN. */
static U32 survey(void) {
    Config c;
    U32 rc=config(cm.key,&c),total=0;
    clear(&c,sizeof(c));
    if (!absent(rc)) return rc ? rc : 13021;
    for (U32 k=0;k<4;++k) {
        U32 size=sizeof(entries);
        entries.version=4;
        rc=cm.api.list(providers[k],&entries,&size);
        if (!rc && (!valid_list(size) || total+entries.count>LIMIT)) rc=13;
        for (U32 i=0;!rc && i<entries.count;++i) {
            Wide *p=entries.name[i];
            if (matches(p) || ((p[0]|32)=='l' && (p[1]|32)=='q' &&
                p[2]=='3' && p[3]=='4' && p[4]=='-')) { rc=13021; break; }
            rc=config(p,&c);
            if (!rc && !same_type(c.provider,(const Byte *)&providers[k])) rc=13;
            if (!rc && ims(&c)) rc=13021;
            clear(&c,sizeof(c));
            ++total;
        }
        clear(&entries,sizeof(entries));
        if (rc) return rc;
    }
    return total ? 0 : 13012;
}
int managed_prepare(Managed *s,U32 tick,Log log) {
    cm.s=s; cm.log=log;
    s->pre=s->add=s->own=s->find=s->acquire=s->release=UNKNOWN;
    s->close=s->drop=s->clean=s->channel=s->profile=s->ims=UNKNOWN;
    s->windows=s->bind=s->v4=s->names=s->pco=s->im=UNKNOWN;
    for (U32 i=0;i<13;++i)
        cm.key[i]=i<5 ? L"LQ34-"[i] : L"0123456789abcdef"[(tick>>(4*(12-i)))&15];
    s->pre=load_manager(&cm.api);
    if (!s->pre) {
        cm.initialized=cm.api.init()!=0;
        s->pre=cm.initialized ? survey() : cm_error();
    }
    event(log,"cm_pre",(S32)s->pre);
    return !s->pre;
}

/* Match the original CfgSPCellular type-0 initializer. The v2 block
 * uses IPv4, no credentials, no OEM slot selection and no proxy override. */
static void make_record(Config *c) {
    clear(c,sizeof(*c));
    c->version=4;
    for (U32 i=0;i<16;++i) c->provider[i]=((const Byte *)&providers[0])[i];
    Byte *p=(Byte *)c;
    for (U32 i=0x114;i<0x134;++i) p[i]=255;
    p[0x134]=p[0x148]=p[0x160]=1;
    c->length=0x2c0; c->cellular_version=2;
    c->apn[0]='i'; c->apn[1]='m'; c->apn[2]='s';
    for (U32 i=0x40c;i<0x416;++i) p[i]=255;
}
static U32 verify(int initial) {
    if (!cm.added || cm.conflict) return 13;
    Config c;
    static const Byte zero[16]={0};
    U32 rc=config(cm.key,&c);
    if (!rc) {
        const Byte *p=(const Byte *)&c;
        Byte *q=(Byte *)&cm.saved;
        if (!ims(&c) || !same_type(c.provider,(const Byte *)&providers[0]) ||
            !same_type(c.oem,zero) || p[0x3f4] || p[0x3f5] || p[0x3f6] || p[0x3f7])
            rc=13;
        if (!rc) for (U32 i=0;i<sizeof(c);++i) {
            if (initial) q[i]=p[i];
            else if (p[i]!=q[i]) { rc=13; break; }
        }
        if (rc) cm.conflict=1;
    } else if (initial || absent(rc) || rc==13) cm.conflict=1;
    clear(&c,sizeof(c));
    return rc;
}

static U32 identity(Handle h,int *match) {
    static const Byte cell[16]={0x67,0x31,0xa5,0xf9,0x16,0x40,0x98,0x41,
        0x9b,0x41,0x86,0xd9,0x52,0x2d,0xc0,0x19};
    Details d;
    U32 rc=0;
    *match=0;
    for (U32 k=0;k<2;++k) {
        U32 size=sizeof(d);
        clear(&d,size); d.version=4;
        rc=cm.api.details(h,&d,&size,1-k);
        if (rc) continue;
        if (size<0x328 || size>sizeof(d) || d.version!=4 || !d.name[0]) rc=13;
        else *match=matches(d.name) && same_type(d.type,cell);
        break;
    }
    clear(&d,sizeof(d));
    return rc;
}
static U32 select_config(void) {
    static const U32 ordinary[]={4,1,3,2,1}, any[]={4,0};
    for (U32 pass=0;pass<2;++pass) {
        cm.session=cm.api.create();
        if (!cm.session || cm.session==BAD) { cm.session=0; return cm_error(); }
        U32 rc=cm.api.timeout(cm.session,15000);
        if (rc) return rc;
        rc=cm.api.requirements(cm.session,pass ? any : ordinary,
                               pass ? sizeof(any) : sizeof(ordinary));
        if (rc) return rc;
        for (U32 i=0;i<LIMIT;++i) {
            Handle h=0;
            rc=i ? cm.api.next(cm.session,&h) : cm.api.first(cm.session,cm.key,0,&h);
            if (rc==13012) break;
            if (rc || !h || h==BAD) return rc ? rc : 13;
            ++cm.s->seen;
            int match=0;
            rc=identity(h,&match);
            if (rc) return rc;
            if (match) { cm.candidate=h; return 0; }
        }
        cm.s->close=cm.api.close(cm.session);
        cm.session=0;
        if (cm.s->close) return cm.s->close;
    }
    return 13012;
}
int managed_select(void) {
    Managed *s=cm.s;
    if (!s || !cm.initialized || s->pre || s->add!=UNKNOWN) return 0;
    Config c;
    U32 rc=config(cm.key,&c);
    clear(&c,sizeof(c));
    if (!absent(rc)) { s->pre=rc ? rc : 13021; return 0; }
    make_record(&c);
    s->add=cm.api.add(cm.key,&c,sizeof(c));
    clear(&c,sizeof(c));
    event(cm.log,"cm_add",(S32)s->add);
    if (s->add) return 0;
    cm.added=1;
    s->own=verify(1);
    if (s->own) return 0;
    s->find=select_config();
    event(cm.log,"cm_select",(S32)s->find);
    return !s->find;
}
int managed_acquire(void) {
    Managed *s=cm.s;
    int match=0;
    if (!cm.candidate || !cm.session || s->find || s->acquire!=UNKNOWN) return 0;
    s->find=identity(cm.candidate,&match);
    if (!s->find && !match) s->find=13003;
    if (s->find) return 0;
    s->own=verify(0);
    if (s->own) return 0;
    s->acquire=cm.api.acquire(cm.candidate);
    event(cm.log,"cm_acquire",(S32)s->acquire);
    return !s->acquire;
}
int managed_finish(void) {
    Managed *s=cm.s;
    if (!s) return 1;
    int clean=1;
    if (cm.session) {
        if (!s->acquire) s->release=cm.api.release(cm.candidate);
        s->close=cm.api.close(cm.session);
        cm.session=0;
    }
    if ((s->close!=UNKNOWN && s->close) || (!s->acquire && s->release)) clean=0;
    if (cm.added && clean && !verify(0)) {
        s->drop=cm.api.remove(cm.key);
        event(cm.log,"cm_remove",(S32)s->drop);
    }
    if (s->add!=UNKNOWN) {
        Config c;
        U32 rc=config(cm.key,&c);
        clear(&c,sizeof(c));
        s->clean=absent(rc) ? 0 : rc ? rc : 13;
        if (s->clean || (cm.added && s->drop)) clean=0;
    }
    if (cm.initialized) cm.api.deinit();
    clear(&cm,sizeof(cm));
    return clean;
}
