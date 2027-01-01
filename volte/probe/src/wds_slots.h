#ifndef LUMIA_WDS_SLOTS_H
#define LUMIA_WDS_SLOTS_H
#include "probe.h"

typedef struct { U32 bits[8], count; } Slots;
/* The driver compares profile types and indices, including the technology
 * byte. Index 255 doubles as its no-match sentinel. Permit 3GPP2 index 0. */
static int parse_list(Slots *s,const Byte *p,U32 n,U32 kind) {
    if (!n) return 0;
    U32 at=1;
    for (U32 i=0;i<p[0];++i) {
        if (n-at<3 || p[at]!=kind) return 0;
        U32 id=p[at+1], len=p[at+2], mask=1u<<(id&31);
        if ((!kind && !id) || id==255 || len>50 || len>n-at-3) return 0;
        if (s->bits[id>>5]&mask) return 0;
        s->bits[id>>5]|=mask;
        at+=3+len;
    }
    s->count=*p;
    return at==n;
}

#endif
