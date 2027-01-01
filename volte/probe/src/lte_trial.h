#ifndef LUMIA_LTE_TRIAL_H
#define LUMIA_LTE_TRIAL_H
#include "call_watch.h"

#if STATUS_PROBE == 36
#define LTE_VERSION "0.36"
enum { MAX_DEST=11 };
#else
#if STATUS_PROBE == 37
#define LTE_VERSION "0.37"
#elif STATUS_PROBE == 38
#define LTE_VERSION "0.38"
#else
#define LTE_VERSION "0.39"
#endif
/* The optional '+' counts as a byte in the QMI string. */
enum { MAX_DIGITS=15, MAX_DEST=1+MAX_DIGITS };
#endif

typedef struct {
    Byte number[MAX_DEST+1];
#if STATUS_PROBE >= 38
    U32 roaming;
#endif
#if STATUS_PROBE == 39
    U32 hidden;
#endif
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
