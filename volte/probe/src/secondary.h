#ifndef LUMIA_SECONDARY_H
#define LUMIA_SECONDARY_H
#include "links.h"

typedef struct { U32 valid,count,lte,other; } DataRows;

typedef struct {
    const U16 *gate;
    DataRows sys[2];
    Outcome create,drop,last;
    U32 unique,owned,v4,label,restored,primary,route,uncertain,opened,closed;
} Secondary;

U32 try_secondary(const Client *api,Log log,Secondary *s,U32 tick);
#endif
