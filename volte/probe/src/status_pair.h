#ifndef LUMIA_STATUS_PAIR_H
#define LUMIA_STATUS_PAIR_H
#include "probe.h"

typedef struct {
    Outcome result[2];
    U32 registered, registration, voice, rat;
} Snapshot;

void status_get(const Client *api,void *client,Snapshot *s,U32 index);

#if STATUS_PROBE == 23
void status_flag(const Client *api,void *client,Outcome *o,U32 *value,U32 kind);
#endif

#if STATUS_PROBE == 19
typedef struct {
    Snapshot samples[2];
    Outcome manager[2], on[2], off[2];
    U32 mode[2], count[3], waited, opened[2];
    S32 connect[2], release[2];
} Startup;

S32 open_ipc(const Client *api,const Service *service,Indication cb,
             void *context,void **client);
void get_manager(const Client *api,void *client,Outcome *o,U32 *mode);
void notifications(const Client *api,void *client,Outcome *o,U32 imsa,Byte enable);
U32 probe_startup(const Client *api,Log log,Startup *s);
#endif
#endif
