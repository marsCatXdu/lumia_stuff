#ifndef LUMIA_SESSION_H
#define LUMIA_SESSION_H
#include "links.h"

/* Only the foreground 0.24 trial links these commands. Each has one
 * fixed purpose. In particular there is no profile modification command. */
enum Operation { HOME, IDLE, V6_CLIENT, INVENTORY, CREATE_TEMP, VERIFY_TEMP,
                 START_IMS, STOP_OWN, REMOVE_TEMP };
enum { LABEL_SIZE=13 };
typedef struct {
    U32 slot, handle;
    Byte label[LABEL_SIZE];
} Ticket;
typedef struct {
    Outcome result;
    U32 slot, handle, owned, flags, home, idle, list;
    U32 simple, domain, verbose;
} Answer;
typedef struct {
    Links before, after;
    Link live;
    WindowsLinks win;
    Outcome create, start, stop, remove, last;
    const U16 *gate;
    U32 slot, verified, opened, issue, pending, released, down, restored;
    U32 attempted, base, route, simple, domain, verbose;
} Session;

void session_request(const Client *api,void *h,Log log,enum Operation op,
                     const Ticket *t,Answer *a);
U32 try_session(const Client *api,Log log,Session *s,U32 tick);
#endif
