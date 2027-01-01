#ifndef LUMIA_LTE_TRIAL_H
#define LUMIA_LTE_TRIAL_H
#include "call_watch.h"

typedef struct {
    Byte number[12];
    U32 confirmed,stamp;
    const U16 *gate;
    CallWatch watch;
    Outcome home,idle,dial,end;
    U32 has_id,why,ms,empty,manual,timer,check,requested,released,opened;
} LteTrial;

void wipe_number(LteTrial *);
int select_number(LteTrial *,const U16 *,U32);
U32 try_lte_call(const Client *,Log,LteTrial *);
#endif
