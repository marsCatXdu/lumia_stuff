#ifndef LUMIA_MANAGED_H
#define LUMIA_MANAGED_H
#include "probe.h"

/* One per-process transaction. No handles, names or addresses in the report. */
typedef struct {
    U32 pre,add,own,find,seen,acquire,release,close,drop,clean;
    U32 channel,profile,ims,windows,bind,v4,names,pco,im,samples;
} Managed;
int managed_prepare(Managed *s,U32 tick,Log log);
int managed_select(void);
int managed_acquire(void);
int managed_finish(void);
U32 bind_secondary(U32 ip);
#endif
