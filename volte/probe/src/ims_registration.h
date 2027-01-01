#ifndef LUMIA_IMS_REGISTRATION_H
#define LUMIA_IMS_REGISTRATION_H
#include "probe.h"

#if STATUS_PROBE == 41
#define IMS_VERSION "0.41"
#define IMS_TITLE_VERSION L"0.41"
#else
#define IMS_VERSION "0.40"
#define IMS_TITLE_VERSION L"0.40"
#endif

enum { INSPECT, REGISTER, RESTORE, TRY_ONCE };
enum { DM_INVALID=2, DM_FAILURE=3 };
U32 ims_windows_mode(void);
typedef struct {
    Outcome manager, registration, service, system;
    U32 mode, windows, registered, state, failure, voice, rat, domain, support;
} ImsStatus;
typedef struct {
    ImsStatus before, after;
    Outcome attach, idle, change;
    const U16 *gate;
    U32 offer, approved, stamp, hidden, attempted, roaming, checks, elapsed;
    U32 opened, released, ack_saved, receipt, write_ms;
    U32 saw_reg, saw_voice, last_error;
} Registration;

int local_report_ok(void);
int ims_active(const ImsStatus *);
int ims_voice(const ImsStatus *);
U32 ims_run(const Client *,Log,const U16 *,Registration *);
#endif
