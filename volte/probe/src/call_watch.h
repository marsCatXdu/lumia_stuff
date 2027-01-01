#ifndef LUMIA_CALL_WATCH_H
#define LUMIA_CALL_WATCH_H
#include "probe.h"

/* ready and finish cross the worker/UI boundary. The rest is read only
 * after the worker has returned. No call number or caller ID is retained. */
typedef struct {
    U32 ready,finish;
    Outcome first;
    U32 polls,lists,events,bad,missing,gap,elapsed,release;
    U32 seen,setup,alert,talk,ended,ip_lte,connected,legacy,other,mixed;
    U32 best_state,best_type,best_mode,reason;
} CallWatch;

U32 watch_call(const Client *,Log,CallWatch *);
#endif
