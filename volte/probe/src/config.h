#ifndef LUMIA_CONFIG_H
#define LUMIA_CONFIG_H

/* The version-4 CM record wraps a version-2 cellular block. Check the
 * reported layout before inspecting any fields. */
typedef struct {
    U32 version;
    Byte common[0x100], provider[16], rest[0x40];
    U32 length, cellular_version;
    Byte reserved[8];
    Wide apn[64];
    Byte unused[0x3fc-0x1e4], oem[16], tail[12];
} Config;
_Static_assert(sizeof(Config)==0x418,"RM-892 configuration size");
_Static_assert(__builtin_offsetof(Config,provider)==0x104,"provider type");
_Static_assert(__builtin_offsetof(Config,apn)==0x164,"APN field");
_Static_assert(__builtin_offsetof(Config,oem)==0x3fc,"OEM ID field");

#if STATUS_PROBE != 34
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

#endif
static int valid_layout(const Config *record,U32 size) {
    return size==sizeof(*record) && record->version==4 &&
           record->length==0x2c0 && record->cellular_version==2;
}

#if STATUS_PROBE != 34
static U32 config_group(const Config *record) {
    Byte ascii[64];
    U32 n=0;
    while (n<64 && record->apn[n] && record->apn[n]<=127) {
        ascii[n]=(Byte)record->apn[n];
        ++n;
    }
    /* At 63 characters a longer APN may already be truncated. */
    U32 group=(n>=63 || record->apn[n]) ? UNUSABLE_APN : match_apn(ascii,n,0);
    clear(ascii,sizeof(ascii));
    return group;
}
#endif

#endif
