#ifndef LUMIA_WATCH_H
#define LUMIA_WATCH_H
#include "probe.h"

/* UNKNOWN distinguishes an unattempted step from success or a zero count. */
typedef struct {
    U32 imsa, node, before, publish, during, local, wait, read;
    U32 peer0, request, message, activate;
    U32 withdraw, close, after, error;
} Watch;

enum { WAIT_IDLE=1, WAIT_PACKET, WAIT_LATE };
U32 watch_dcm(Log log, Watch *out);
#endif
