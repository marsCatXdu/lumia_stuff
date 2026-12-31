/* RM-892 WP8.1. Local CM reads only. No acquisition or configuration writes. */
#include "manager.h"

WIN U32 RegGetValueW(Handle,const Wide *,const Wide *,U32,U32 *,void *,U32 *);

/* The 925 CmOemUtil helper supplies a 1000-byte version-4 record, compares
 * the type at 0x318 and passes the name at +4 to its next operation. Bound
 * the comparison to 64 UTF-16 units. Reject long names, never use a prefix. */
typedef struct {
    U32 version;
    Wide name[64];
    Byte unused[0x318-132], type[16], tail[1000-0x328];
} Details;
_Static_assert(sizeof(Details)==1000, "RM-892 details size");
_Static_assert(__builtin_offsetof(Details,type)==0x318, "connection type");
typedef struct { Wide name[64]; Byte type[16]; } Key;
typedef struct { Key keys[9]; U32 count; Details data; } Scratch;

static const Byte cellular[16]={
    0x67,0x31,0xa5,0xf9,0x16,0x40,0x98,0x41,0x9b,0x41,0x86,0xd9,0x52,0x2d,0xc0,0x19
};
static const Byte wifi[16]={
    0x01,0xb4,0x68,0x85,0x8e,0x85,0x7b,0x4b,0xb3,0xdf,0x0f,0xd4,0x92,0x7f,0x13,0x1b
};

static void clear(void *p, U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}
static int same_type(const Byte *a, const Byte *b) {
    for (U32 i=0;i<16;++i) if (a[i]!=b[i]) return 0;
    return 1;
}
static int same_key(const Key *key, const Details *d) {
    if (!same_type(key->type,d->type)) return 0;
    for (U32 i=0;i<64;++i) {
        if (key->name[i]!=d->name[i]) return 0;
        if (!d->name[i]) return 1;
    }
    return 0;
}
static U32 classify(Scratch *s, U32 size, Selection *r) {
    const Details *d=&s->data;
    if (size<0x328 || size>sizeof(*d) || d->version!=4 || !d->name[0]) return 13;
    U32 n=0, present=0;
    while (n<64 && d->name[n]) ++n;
    for (U32 i=0;i<16;++i) present |= d->type[i];
    if (n==64 || !present) return 13;
    U32 k=0;
    while (k<s->count && !same_key(&s->keys[k],d)) ++k;
    if (k>=9) return 13;
    if (k==s->count) {
        for (U32 i=0;i<=n;++i) s->keys[k].name[i]=d->name[i];
        for (U32 i=0;i<16;++i) s->keys[k].type[i]=d->type[i];
        ++s->count;
    }
    r->group=k+1;
    r->kind=same_type(d->type,cellular) ? 'C' : same_type(d->type,wifi) ? 'W' : 'O';
    return 0;
}

static void describe(Manager *api, Scratch *s, Log log, Handle h, const Wide *name, Selection *r) {
    Details *d=&s->data;
    U32 size=sizeof(*d);
    clear(d,size);
    d->version=4;
    U32 rc=name ? api->named(name,d,&size) : api->details(h,d,&size,1);
    event(log,name ? "by_name" : "by_handle",(S32)rc);
    if (!name && rc) {
        /* The stock basic API is the level-zero case. Discard partial data. */
        size=sizeof(*d);
        clear(d,size);
        d->version=4;
        rc=api->details(h,d,&size,0);
        r->basic=1;
        event(log,"basic",(S32)rc);
    }
    if (rc) { r->tag=L"D"; r->error=rc; }
    else {
        r->error=classify(s,size,r);
        if (r->error) {
            r->tag=L"V";
            event(log,"invalid_record_size",(S32)size);
        }
    }
    clear(d,sizeof(*d));
    event(log,"group",(S32)r->group);
    event(log,"kind",(S32)r->kind);
}

static void first(Manager *api, Scratch *s, Log log, const Wide *name, Selection *r, U32 *close) {
    Handle session=api->create();
    if (!session) {
        r->error=cm_error(); r->tag=L"E";
        event(log,"session_error",(S32)r->error);
        return;
    }
    Handle h=0;
    U32 rc=api->requirements(session,criteria,sizeof(criteria));
    event(log,"requirements",(S32)rc);
    if (rc) { r->error=rc; r->tag=L"R"; }
    else {
        rc=api->first(session,name,0,&h);
        event(log,"first",(S32)rc);
        if (rc) { r->error=rc; r->tag=L"F"; }
        else if (!h || h==BAD) { r->error=13; r->tag=L"H"; }
        else describe(api,s,log,h,0,r);
    }
    *close=api->close(session);
    event(log,"close",(S32)*close);
}

#if STATUS_PROBE == 9
/* Default UX values only. Never enumerate subscriber-specific keys. */
static void setting(Log log, const Wide *label, Setting *out) {
    static const Wide key[]=L"Software\\Microsoft\\Cellular\\MVSettings\\IMSISpecific\\Default\\CellUX";
    U32 size=4,type=0,value=0;
    out->error=RegGetValueW((Handle)0x80000002u,key,label,0x20000010u,&type,&value,&size);
    if (!out->error && (type!=4 || size!=4)) out->error=13;
    event(log,"setting_error",(S32)out->error);
    if (!out->error) {
        out->value=value>1 ? 2 : value;
        event(log,"setting_class",(S32)out->value);
    }
}

U32 compare_routes(Log log, Routes *out) {
    Manager api;
    log("default_toggle");
    setting(log,L"ShowVoLTEToggle",&out->toggle);
    log("default_status");
    setting(log,L"VoLTEStatus",&out->status);
    out->load_error=load_manager(&api);
    event(log,"cm_load_error",(S32)out->load_error);
    if (out->load_error) return 1;
    out->init=api.init()!=0;
    event(log,"cm_init",(S32)out->init);
    if (!out->init) return 1;

    /* The largest scratch object is 2.3 KiB. It never enters the UI state. */
    Scratch s;
    clear(&s,sizeof(s));
    U32 failed=0;
    for (U32 i=0;i<5;++i) {
        event(log,"selector",(S32)i);
        first(&api,&s,log,names[i==4 ? 0 : i],&out->first[i],&out->close);
        if (!out->first[i].group) failed=1;
        if (out->close) { failed=1; break; }
        if (i<4) describe(&api,&s,log,0,names[i],&out->direct[i]);
    }
    clear(&s,sizeof(s));
    api.deinit();
    return failed;
}

#elif STATUS_PROBE == 10 || STATUS_PROBE == 11
#if STATUS_PROBE == 11
/* The version-4 CM record wraps a version-2 cellular block. Read only its
 * APN and OEM connection ID. Unrecognized layouts must fail closed. */
typedef struct {
    U32 version;
    Byte common[0x150];
    U32 length, cellular_version;
    Byte reserved[8];
    Wide apn[64];
    Byte unused[0x3fc-0x1e4], oem[16], tail[12];
} Config;
_Static_assert(sizeof(Config)==0x418,"RM-892 configuration size");
_Static_assert(__builtin_offsetof(Config,apn)==0x164,"APN field");
_Static_assert(__builtin_offsetof(Config,oem)==0x3fc,"OEM ID field");

static U32 oem_class(const Byte *p) {
    static const Byte ids[3][16]={
        {0x1d,0xc9,0x76,0x94,0x8f,0x60,0xb6,0x47,0x85,0x6a,0x1d,0x90,0xc1,0xbe,0xd3,0x33},
        {0xa0,0x4d,0x61,0x6f,0xaf,0xbe,0x3b,0x49,0xbf,0xbf,0x44,0x5c,0x78,0x2a,0xae,0xa0},
        {0x5c,0x3d,0xd8,0xa4,0x90,0x00,0x85,0x4e,0x99,0x99,0x4e,0xc0,0xbf,0xf2,0x31,0x17}
    };
    static const Byte zero[16]={0};
    if (same_type(p,zero)) return NO_OEM;
    for (U32 i=0;i<3;++i) if (same_type(p,ids[i])) return i+1;
    return OEM_OTHER;
}

static void read_config(Manager *api,const Wide *name,Log log,NameCheck *c) {
    Config record;
    clear(&record,sizeof(record));
    U32 size=sizeof(record);
    record.version=4;
    U32 rc=api->config(name,&record,&size);
    event(log,"cm_config_rc",(S32)rc);
    Selection *r=&c->config;
    if (rc) { r->tag=L"D"; r->error=rc; }
    else if (size!=sizeof(record) || record.version!=4 ||
             record.length!=0x2c0 || record.cellular_version!=2) {
        r->tag=L"V"; r->error=13;
    } else {
        c->oem=oem_class(record.oem);
        Byte ascii[64];
        U32 n=0;
        while (n<64 && record.apn[n] && record.apn[n]<=127) {
            ascii[n]=(Byte)record.apn[n];
            ++n;
        }
        /* At 63 characters a longer APN may already be truncated. */
        c->apn=(n>=63 || record.apn[n]) ? UNUSABLE_APN : match_apn(ascii,n,0);
        clear(ascii,sizeof(ascii));
        r->group=1;
    }
    clear(&record,sizeof(record));
    event(log,"cm_oem",(S32)c->oem);
    event(log,"cm_apn_group",(S32)c->apn);
}
#endif

/* The selector is a policy input. Use the returned cellular name as the
 * positive control for direct lookup. Compare it only in local memory. */
U32 check_names(Log log, NameCheck *out) {
    Manager api;
    out->load_error=load_manager(&api);
    event(log,"cm_load_error",(S32)out->load_error);
    if (out->load_error) return 1;
    out->init=api.init()!=0;
    event(log,"cm_init",(S32)out->init);
    if (!out->init) return 1;
    Scratch s;
    clear(&s,sizeof(s));
    first(&api,&s,log,names[0],&out->net,&out->close);
    if (!out->close) {
        if (out->net.group && out->net.kind=='C') {
            log("returned_name");
            describe(&api,&s,log,0,s.keys[out->net.group-1].name,&out->own);
        }
#if STATUS_PROBE == 11
        if (out->net.group && out->net.group==out->own.group)
            read_config(&api,s.keys[out->net.group-1].name,log,out);
#else
        log("dummy");
        describe(&api,&s,log,0,names[1],&out->dummy);
#endif
    }
    clear(&s,sizeof(s));
    api.deinit();
#if STATUS_PROBE == 11
    if (!out->config.group || out->apn==UNUSABLE_APN) return 1;
#endif
    return out->close || !out->net.group || out->net.group!=out->own.group;
}
#endif
