#ifndef LUMIA_PAIRED_H
#define LUMIA_PAIRED_H
#include "secondary.h"

typedef struct {
    const U16 *gate;
    Outcome create[2],drop[2];
    U32 read[2],match[4],restored,primary,route,uncertain,opened,closed;
} Paired;

U32 try_pair(const Client *api,Log log,Paired *s,U32 tick);
#endif
