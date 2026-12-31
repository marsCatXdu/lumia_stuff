#ifndef PROBE_RADIO_H
#define PROBE_RADIO_H
#include "probe.h"

enum { EQUIPMENT, DM_VOICE, DM_T1, DM_SMS, IMS_STATUS, RIL_COUNT };
enum { NONE, SUCCESS, LOAD_ERR, INIT_ERR, SUBMIT_ERR, RESULT_ERR, NO_REPLY, BAD_REPLY };
typedef struct {
    U32 state, code, bytes, value;
} Readback;
typedef struct {
    U32 opened, transport, instance;
    S32 release;
    Outcome replies[3];
} Direct;
typedef struct {
    Readback start, reads[RIL_COUNT], close;
    Direct ims, wms;
    U32 raw_switch;
} Radio;
U32 read_radio(Log log,Radio *r);
U32 direct_reads(const Client *api,Log log,Radio *r);
#endif
