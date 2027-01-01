#ifndef LUMIA_PAIRED_H
#define LUMIA_PAIRED_H
#include "secondary.h"

#if STATUS_PROBE == 34
#include "managed.h"
#endif
typedef struct {
#if STATUS_PROBE == 34
    Managed cm;
#endif
    const U16 *gate;
    Outcome create[2],drop[2];
    U32 read[2],match[4],restored,primary,route,uncertain,opened,closed;
} Paired;

U32 try_pair(const Client *api,Log log,Paired *s,U32 tick);
#endif
