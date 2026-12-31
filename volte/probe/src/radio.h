#ifndef PROBE_RADIO_H
#define PROBE_RADIO_H
#include "probe.h"

#if STATUS_PROBE >= 14
#if STATUS_PROBE == 15
enum { EQUIPMENT, CARD_INFO, RIL_COUNT };
#else
enum { EQUIPMENT, CARD_INFO, IMS_STATUS, RIL_COUNT };
#endif
typedef struct {
    U32 total, usim, isim, usim_ready, isim_ready, mf;
} Card;
#else
enum { EQUIPMENT, DM_VOICE, DM_T1, DM_SMS, IMS_STATUS, RIL_COUNT };
#endif
enum { NONE, SUCCESS, LOAD_ERR, INIT_ERR, SUBMIT_ERR, RESULT_ERR, NO_REPLY, BAD_REPLY };
typedef struct {
    U32 state, code, bytes, value;
#if STATUS_PROBE >= 14
    Card apps;
#endif
} Readback;
typedef struct {
    U32 opened, transport, instance;
    S32 release;
    Outcome replies[3];
} Direct;
typedef struct {
    Readback start, reads[RIL_COUNT], close;
#if STATUS_PROBE == 15
    Direct voice;
    U32 calls, speaking, ip, lte, ip_lte, connected;
    U32 files[3], file_errors[3];
#elif STATUS_PROBE == 14
    Card modem;
    Direct uim, wms, imsa;
    U32 registered, reg_state, voice, rat;
#else
    Direct ims, wms;
    U32 raw_switch;
#endif
} Radio;
#if STATUS_PROBE >= 14
void unknown_card(Card *s);
int windows_card(Card *s,const Byte *p,U32 n);
#endif
#if STATUS_PROBE == 15
U32 compare_driver(Log log,Radio *r);
void call_reply(Radio *r,Outcome *o,const Byte *p);
#elif STATUS_PROBE == 14
void card_reply(Radio *r,Outcome *o,U32 sid,U32 msg,const Byte *p);
#endif
U32 read_radio(Log log,Radio *r);
U32 direct_reads(const Client *api,Log log,Radio *r);
#endif
