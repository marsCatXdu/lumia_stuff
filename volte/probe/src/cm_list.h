#ifndef LUMIA_CM_LIST_H
#define LUMIA_CM_LIST_H
static const CmType providers[]={
    {{0xa05dc613u,0x40ade393u,0xcecc89aau,0xd97c2704u}},
    {{0x274ad55au,0x4e354a70u,0x2daeb393u,0xfc27672eu}},
    {{0x6de4c04bu,0x47fab74eu,0x208fe599u,0x926ac097u}},
    {{0x2378e547u,0x46a58312u,0x585c5e90u,0x3b69921eu}}
};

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

#endif
