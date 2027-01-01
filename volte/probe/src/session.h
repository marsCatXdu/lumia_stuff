#ifndef LUMIA_SESSION_H
#define LUMIA_SESSION_H
#include "links.h"
#if STATUS_PROBE >= 27
#include "status_pair.h"
enum { SAMPLES=3 };
typedef struct {
    Proxies proxy;
    U32 im, equal, main_match, trial_match;
} Sample;
#endif

/* Only foreground trials link these commands. Each has one
 * fixed purpose. In particular there is no profile modification command. */
enum Operation { HOME, IDLE, TRIAL_CLIENT, INVENTORY, CREATE_TEMP, VERIFY_TEMP,
                 START_IMS, STOP_OWN, REMOVE_TEMP, THROTTLE, CHECK_V6 };
#if STATUS_PROBE >= 26
enum { TRIAL_FAMILY=4 };
#else
enum { TRIAL_FAMILY=6 };
#endif
enum { LABEL_SIZE=13 };
typedef struct {
    U32 slot, handle;
    Byte label[LABEL_SIZE];
} Ticket;
typedef struct {
    Outcome result;
    U32 slot, handle, owned, flags, home, idle, list;
    U32 simple, domain, verbose;
#if STATUS_PROBE >= 25
    U32 limited, elapsed;
#endif
} Answer;
#if STATUS_PROBE >= 25
typedef struct {
    Outcome result;
    U32 limited;
} Throttle;
#endif
typedef struct {
    Links before, after;
    Link live;
#if STATUS_PROBE >= 27
    Sample samples[SAMPLES];
    U32 observed, read_ms;
    Snapshot imsa;
#endif
    WindowsLinks win;
    Outcome create, start, stop, remove, last;
    const U16 *gate;
    U32 slot, verified, opened, issue, pending, released, down, restored;
    U32 attempted, base, route, simple, domain, verbose;
#if STATUS_PROBE >= 25
    Throttle limits[2];
    U32 elapsed;
#endif
} Session;

void session_request(const Client *api,void *h,Log log,enum Operation op,
                     const Ticket *t,Answer *a);
U32 try_session(const Client *api,Log log,Session *s,U32 tick);
#endif
