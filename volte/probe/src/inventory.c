/* WP8.1 RM-892. Ask only for the four provider types used by
 * CfgSPCellular. Only names from a validated list may reach the getter. */
#include "manager.h"
#include "compare.h"
#include "config.h"

static const CmType providers[]={
    {{0xa05dc613u,0x40ade393u,0xcecc89aau,0xd97c2704u}},
    {{0x274ad55au,0x4e354a70u,0x2daeb393u,0xfc27672eu}},
    {{0x6de4c04bu,0x47fab74eu,0x208fe599u,0x926ac097u}},
    {{0x2378e547u,0x46a58312u,0x585c5e90u,0x3b69921eu}}
};

/* The 925 driver maps these two additional IDs to P2 on the 3GPP GET
 * path. Neither is assumed to be an IMS identifier. */
static int alternate(const Byte *id) {
    static const Byte ids[2][16]={
        {0xe8,0x26,0x18,0xeb,0x5a,0x5d,0xe5,0x4b,0xbe,0x34,0x94,0x3e,0xc6,0x67,0x9d,0xee},
        {0x7a,0x2a,0x38,0xbd,0x77,0x87,0xc5,0x47,0x96,0x9c,0x39,0x02,0x3d,0xb3,0x82,0xe8}
    };
    return same_type(id,ids[0]) || same_type(id,ids[1]);
}

enum { LIMIT=32, UNITS=65 };
typedef struct {
    U32 version, count;
    Wide name[LIMIT][UNITS];
    Byte pad[2];
} Names;
_Static_assert(__builtin_offsetof(Names,name)==8,"CM list header");
_Static_assert(sizeof(((Names *)0)->name[0])==0x82,"CM name stride");
_Static_assert(sizeof(Names)>=0x8c+(LIMIT-1)*0x82,"CM buffer size");
static Names entries;

static int valid_list(U32 size) {
    U32 count=entries.count;
    if (size>sizeof(entries) || size<0x8c || entries.version!=4 ||
        count>LIMIT || (count && size<0x8c+(count-1)*0x82)) return 0;
    for (U32 i=0;i<count;++i) {
        const Wide *p=entries.name[i];
        U32 n=0;
        while (n<UNITS && p[n]) ++n;
        if (!n || n==UNITS) return 0;
        for (U32 j=0;j<i;++j) {
            U32 k=0;
            while (k<=n && entries.name[j][k]==p[k]) ++k;
            if (k>n) return 0;
        }
    }
    return 1;
}

/* Soft clues from template suffixes _v and _m before an optional decimal
 * variant and @WAP. Never return any part of the name to the caller. */
static U32 template_tag(const Wide *name) {
    U32 n=0;
    while (n<UNITS && name[n]) ++n;
    if (n<6 || name[n-4]!='@' || name[n-3]!='W' ||
        name[n-2]!='A' || name[n-1]!='P') return 0;
    n-=4;
    while (n && name[n-1]>='0' && name[n-1]<='9') --n;
    if (n<2 || name[n-2]!='_') return 0;
    return name[n-1]=='v' ? 'v' : name[n-1]=='m' ? 'm' : 0;
}

static void problem(Inventory *v,const Wide *kind,U32 code) {
    if (v->error) return;
    v->error_kind=kind;
    v->error=code;
}

static void count(Count *c,U32 match) {
    ++c->total;
    c->matched+=match;
}

static void inspect(Inventory *v,const Roles *roles,const Config *cfg,const Wide *name) {
    U32 group=config_group(cfg);
    U32 p1=has_key(group) && group==roles->reads[SLOT1].group;
    U32 p2=has_key(group) && group==roles->reads[SLOT2].group;
    U32 id=oem_class(cfg->oem), tag=template_tag(name);
    ++v->read;
    v->p1+=p1;
    v->p2+=p2;
    if (group==EMPTY_APN || group==UNUSABLE_APN) ++v->unknown;
    if (group==UNUSABLE_APN) problem(v,L"A",13);
    if (id==OEM_DATA) count(&v->counts[DATA_ID],p1);
    if (id==OEM_IMS) count(&v->counts[IMS_ID],p2);
    if (alternate(cfg->oem)) count(&v->counts[ALT_ID],p2);
    if (tag=='v') count(&v->counts[V_TAG],p2);
    if (tag=='m') count(&v->counts[M_TAG],p2);
}

static void read_type(Manager *api,Log log,Inventory *v,const Roles *roles,U32 i) {
    U32 size=sizeof(entries);
    entries.version=4;
    U32 rc=api->list(providers[i],&entries,&size);
    event(log,"type",(S32)i);
    event(log,"list_rc",(S32)rc);
    if (rc) { problem(v,L"E",rc); return; }
    if (!valid_list(size)) { problem(v,L"L",13); return; }
    ++v->types;
    v->listed+=entries.count;
    event(log,"listed",(S32)entries.count);
    if (v->listed>LIMIT) { problem(v,L"B",234); return; }
    for (U32 j=0;j<entries.count;++j) {
        const Wide *name=entries.name[j];
        Config cfg;
        clear(&cfg,sizeof(cfg));
        size=sizeof(cfg);
        cfg.version=4;
        rc=api->config(name,&cfg,&size);
        if (rc) problem(v,L"C",rc);
        else if (!valid_layout(&cfg,size) ||
                 !same_type(cfg.provider,(const Byte *)&providers[i]))
            problem(v,L"V",13);
        else inspect(v,roles,&cfg,name);
        clear(&cfg,sizeof(cfg));
    }
}

U32 inventory(Log log,const Roles *roles,Inventory *v) {
    Manager api;
    U32 rc=load_manager(&api);
    if (rc) problem(v,L"W",rc);
    else if (!api.init()) problem(v,L"I",cm_error());
    else {
        for (U32 i=0;i<sizeof(providers)/sizeof(*providers);++i) {
            read_type(&api,log,v,roles,i);
            clear(&entries,sizeof(entries));
        }
        api.deinit();
    }
    event(log,"cm_error",(S32)v->error);
    event(log,"types",(S32)v->types);
    event(log,"read_ok",(S32)v->read);
    event(log,"p1_matches",(S32)v->p1);
    event(log,"p2_matches",(S32)v->p2);
    event(log,"unusable",(S32)v->unknown);
    for (U32 i=0;i<COUNT_KINDS;++i) {
        event(log,"kind",(S32)i);
        event(log,"matches",(S32)v->counts[i].matched);
        event(log,"total",(S32)v->counts[i].total);
    }
    /* Require the P1 data-ID control observed in 0.11. */
    return v->error || !v->counts[DATA_ID].matched ||
           !has_key(roles->reads[SLOT2].group);
}
