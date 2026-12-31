/* A separate, process-lifetime context for each IMSA transport. The QCCI
 * callback cannot wait on the worker, log text, or retain a QMI buffer. */
#include "platform.h"

typedef struct {
    U32 registrations, services, invalid;
    U32 last_registration, last_service;
} Listener;

static Listener listeners[2];
#define ABSENT 255u
#define READ(x) __atomic_load_n(&(x), __ATOMIC_ACQUIRE)
#define WRITE(x,v) __atomic_store_n(&(x), (v), __ATOMIC_RELEASE)
#define COUNT_ONE(x) ((void)__atomic_fetch_add(&(x), 1u, __ATOMIC_RELEASE))

void *observer(U32 index) { return &listeners[index]; }
void listen_for_events(void) { Sleep(8000); }

void on_indication(void *handle, U32 msg, void *payload, U32 n, void *context) {
    (void)handle;
    Listener *l = context;
    if (!l || (msg != 0x23 && msg != 0x24)) return;
    const Byte *p = payload;
    U32 reg = ABSENT, voice = ABSENT, rat = ABSENT;
    if (n > MAX_REPLY || (n && !p)) goto bad;
    while (n) {
        if (n < 3) goto bad;
        U32 tag = p[0], len = p[1] | ((U32)p[2] << 8);
        p += 3; n -= 3;
        if (len > n) goto bad;
        if (msg == 0x23 && tag == 1) {
            if (reg != ABSENT || len != 1 || *p > 1) goto bad;
            reg = *p;
        } else if (msg == 0x24 && (tag == 0x11 || tag == 0x14)) {
            U32 *dst = tag == 0x11 ? &voice : &rat;
            if (*dst != ABSENT || len != 4 || p[1] || p[2] || p[3] || p[0] > 2) goto bad;
            *dst = p[0];
        }
        p += len; n -= len;
    }
    if (msg == 0x23) {
        if (reg == ABSENT) goto bad;
        WRITE(l->last_registration, reg);
        COUNT_ONE(l->registrations);
    } else {
        /* Keep service and RAT together, even if one was omitted. */
        WRITE(l->last_service, voice | (rat << 8));
        COUNT_ONE(l->services);
    }
    return;
bad:
    COUNT_ONE(l->invalid);
}

void read_observer(U32 index, Observation *out, Log log) {
    Listener *l = &listeners[index];
    out->reg_count = READ(l->registrations);
    out->svc_count = READ(l->services);
    out->invalid = READ(l->invalid);
    out->reg = out->reg_count ? READ(l->last_registration) : UNKNOWN;
    U32 pair = READ(l->last_service);
    out->voice = out->svc_count && (pair & 255) != ABSENT ? pair & 255 : UNKNOWN;
    out->rat = out->svc_count && (pair >> 8) != ABSENT ? pair >> 8 : UNKNOWN;
    event(log, "registration_events", (S32)out->reg_count);
    event(log, "service_events", (S32)out->svc_count);
    event(log, "invalid_events", (S32)out->invalid);
    if (out->reg != UNKNOWN) event(log, "event_registration", (S32)out->reg);
    if (out->voice != UNKNOWN) event(log, "event_voice", (S32)out->voice);
    if (out->rat != UNKNOWN) event(log, "event_rat", (S32)out->rat);
}
