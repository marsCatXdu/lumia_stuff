#ifndef LUMIA_ACTIVE_H
#define LUMIA_ACTIVE_H
#include "links.h"
#include "status_pair.h"

typedef struct {
    U32 index;
    Snapshot imsa;
    Outcome ims[2], sms;
    U32 test, volte, registered;
    S32 error[3];
} Side;

enum { NOT_CHECKED, SAME, CHANGED, INCOMPLETE };
typedef struct {
    Links start, end;
    Side side[2];
    U32 paired, checked, opened;
    S32 release_fail;
} Active;

U32 compare_active(const Client *api,Log log,Active *s);
#endif
