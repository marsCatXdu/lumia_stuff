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
#if STATUS_PROBE == 17
U32 watch_dcm(Log log, Watch *out);
#else
enum { PRE, DATA_ONLY, BOTH, POST, PHASES };
typedef struct {
    Outcome result[2];
    U32 registered, registration, voice, rat;
} Snapshot;

typedef struct {
    Watch ports[2]; /* DCM then RTP */
    Snapshot samples[PHASES];
    U32 first, phase, opened, unsafe;
    S32 connect, release;
} Comparison;

S32 open_imsa(const Client *api,void **client);
void status_get(const Client *api,void *client,Snapshot *s,U32 index);
U32 compare_services(const Client *api,Log log,Comparison *out);
#endif
#endif
