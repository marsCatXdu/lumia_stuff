/* Single-run, read-only QMI client. No arbitrary request or payload interface. */
#include "probe.h"

typedef struct {
    const char *name;
    Service service;
    U16 queries[3];
} Target;

/* These numbers are service-specific. 0x001e is Get Supported Messages.
 * All requests have empty payloads. Service majors are protocol versions,
 * independent of the client library's IDL descriptor layout. */
static const Target targets[] = {
    {"DMS",   {4, 1, 0x02, MAX_REPLY, {0}}, {0x23}},       /* Get Revision */
    {"NAS",   {4, 1, 0x03, MAX_REPLY, {0}}, {0x4d}},       /* Get System Info */
    {"VOICE", {4, 2, 0x09, MAX_REPLY, {0}}, {0x1e}},
    {"WDS",   {4, 1, 0x01, MAX_REPLY, {0}}, {0x1e}},
    {"IMS",   {4, 1, 0x12, MAX_REPLY, {0}}, {0x29, 0x37}}, /* Get VoIP / QIPCALL */
    {"IMSA",  {4, 1, 0x21, MAX_REPLY, {0}}, {0x20, 0x21}}  /* Registration / services */
};
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))

/* Static storage keeps the ARM stack small and descriptors alive across release. */
static Byte reply[MAX_REPLY];
static Endpoint endpoints[COUNT(targets)][4];
static U32 available[COUNT(targets)];

void event(Log log, const char *label, S32 value) {
    char line[96], rev[12];
    U32 len = 0, n = 0, v = (U32)value;
    while (*label && len < 76) line[len++] = *label++;
    line[len++] = '=';
    if (value < 0) { line[len++] = '-'; v = 0u - v; }
    do {
        U32 q = (U32)(((unsigned long long)v * 0xcccccccdu) >> 35);
        rev[n++] = (char)('0' + (v - 10u * q));
        v = q;
    } while (v);
    while (n) line[len++] = rev[--n];
    line[len] = 0;
    log(line);
}

static U32 le16(const Byte *b) { return b[0] | ((U32)b[1] << 8); }
static U32 le32(const Byte *b) { return le16(b) | (le16(b + 2) << 16); }
typedef struct { const Byte *ptr; U32 size; } Field;

static void scalar(Log log, const char *key, Field field, U32 width, U32 *out) {
    if (!field.ptr) return;
    if (field.size != width) { event(log, "unexpected_width", (S32)field.size); return; }
    U32 v = width == 1 ? *field.ptr : le32(field.ptr);
    if (out) *out = v;
    event(log, key, (S32)v);
}

static void support(Log log, Field f, U32 bit, const char *label) {
    if (!f.ptr || f.size < 2 || le16(f.ptr) != f.size - 2 || bit / 8 >= f.size - 2) return;
    event(log, label, (f.ptr[2 + bit / 8] >> (bit % 8)) & 1);
}

/* Retain only selected numeric fields. Do not print network identifiers,
 * revision strings, location, free-text errors or raw modem data. */
static int decode(Log log, U32 sid, U32 msg, U32 size, Summary *s, Outcome *out) {
    Field fields[0x2b];
    for (U32 i = 0; i < COUNT(fields); ++i) { fields[i].ptr = 0; fields[i].size = 0; }
    if (size > MAX_REPLY) return 0;
    for (U32 offset = 0; offset < size;) {
        if (size - offset < 3) return 0;
        U32 type = reply[offset], length = le16(reply + offset + 1);
        offset += 3;
        if (length > size - offset) return 0;
        if (type < COUNT(fields)) {
            if (fields[type].ptr) return 0;
            fields[type].ptr = reply + offset;
            fields[type].size = length;
        }
        offset += length;
    }
    if (!fields[2].ptr || fields[2].size != 4) return 0;
    U32 result = le16(fields[2].ptr), error = le16(fields[2].ptr + 2);
    if (result > 1 || (result == 0 && error != 0)) return 0;
    ++s->replies;
    event(log, "qmi_result", (S32)result);
    event(log, "qmi_error", (S32)error);
    if (result) {
        out->state = REJECTED;
        out->code = (S32)error;
        if (!s->first_qmi_error) s->first_qmi_error = error;
        ++s->failures; return 1;
    }
    out->state = ACCEPTED;
    ++s->successes;
    if (sid == 2) s->dms_ok = 1;
    if (sid == 3) {
        scalar(log, "nas_lte_voice_support", fields[0x21], 1, 0);
        scalar(log, "nas_lte_ims_voice_available", fields[0x29], 1, 0);
        scalar(log, "nas_lte_voice_domain", fields[0x2a], 4, 0);
    }
    if (sid == 9) support(log, fields[0x10], 0x20, "voice_dial_advertised");
    if (sid == 1) support(log, fields[0x10], 0x2d, "wds_get_current_settings_advertised");
    if (sid == 0x12 && msg == 0x37)
        scalar(log, "ims_volte_enabled", fields[0x13], 1, &s->volte);
    if (sid == 0x21 && msg == 0x20) {
        scalar(log, "imsa_registered_legacy", fields[0x10], 1, &s->registered);
        scalar(log, "imsa_registration_status", fields[0x12], 4, &s->reg_status);
        scalar(log, "imsa_registration_rat", fields[0x14], 4, 0);
    }
    if (sid == 0x21 && msg == 0x21) {
        scalar(log, "imsa_sms_status", fields[0x10], 4, 0);
        scalar(log, "imsa_voice_status", fields[0x11], 4, &s->voice_status);
        scalar(log, "imsa_voice_rat", fields[0x14], 4, &s->voice_rat);
    }
    return 1;
}

static void query(const Client *api, Log log, Summary *s, void *handle, U32 sid, U32 msg) {
    Outcome scratch;
    Outcome *out = sid == 0x12 ? &s->ims[msg == 0x37] :
                   sid == 0x21 ? &s->imsa[msg == 0x21] : &scratch;
    Byte empty = 0;
    U32 size = 0;
    event(log, "request", (S32)msg);
    /* This build of qccium checks the request pointer even for zero bytes. */
    S32 rc = api->get(handle, msg, &empty, 0, reply, MAX_REPLY, &size, TIMEOUT_MS);
    event(log, "transport_rc", rc);
    if (rc) {
        out->state = TRANSPORT;
        out->code = rc;
        if (!s->first_transport_error) s->first_transport_error = rc;
        ++s->failures; return;
    }
    if (!decode(log, sid, msg, size, s, out)) {
        out->state = MALFORMED;
        ++s->malformed;
        log("invalid_or_missing_qmi_result");
    }
    for (U32 k = 0; k < size && k < MAX_REPLY; ++k) ((volatile Byte *)reply)[k] = 0;
}

void probe(const Client *api, Log log, Summary *s) {
    /* Freestanding ARM, no CRT memset import. */
    for (U32 i = 0; i < sizeof(*s); ++i) ((volatile Byte *)s)[i] = 0;
    s->voice_status = s->voice_rat = UNKNOWN;
    s->registered = s->reg_status = s->volte = UNKNOWN;
    log("[discovery]");
    for (U32 i = 0; i < COUNT(targets); ++i) {
        const Target *t = &targets[i];
        U32 n = COUNT(endpoints[i]), total = 0;
        log(t->name);
        event(log, "service", (S32)t->service.id);
        event(log, "major", (S32)t->service.major);
        S32 rc = api->list(&t->service, endpoints[i], &n, &total);
        if (t->service.id == 2) s->dms_list = rc;
        if (t->service.id == 18) s->ims_list = rc;
        if (t->service.id == 33) s->imsa_list = rc;
        event(log, "list_rc", rc);
        event(log, "found", (S32)total);
        available[i] = !rc && n && n <= COUNT(endpoints[i]) && n <= total ? n : 0;
        if (!available[i]) continue;
        ++s->listed;
        if (t->service.id == 0x12) s->ims_visible = 1;
        if (t->service.id == 0x21) s->imsa_visible = 1;
    }
    log("[queries]");
    for (U32 i = 0; i < COUNT(targets); ++i) {
        const Target *t = &targets[i];
        for (U32 j = 0; j < available[i]; ++j) {
            void *handle = 0;
            log(t->name);
            event(log, "endpoint_index", (S32)j);
            S32 rc = api->open(&endpoints[i][j], &t->service, 0, 0, 0, &handle);
            event(log, "open_rc", rc);
            if (rc || !handle) {
                if (!s->first_open_error) s->first_open_error = rc ? rc : -1;
                ++s->failures; continue;
            }
            ++s->opened;
            for (U32 k = 0; k < COUNT(t->queries) && t->queries[k]; ++k)
                query(api, log, s, handle, t->service.id, t->queries[k]);
            rc = api->release(handle);
            event(log, "release_rc", rc);
            if (rc) { ++s->failures; log("stopped_after_release_error"); return; }
            break; /* Only query the first endpoint that opens for each service. */
        }
    }
    log("[summary]");
    event(log, "visible_services", (S32)s->listed);
    event(log, "opened_clients", (S32)s->opened);
    event(log, "qmi_replies", (S32)s->replies);
    event(log, "successful_gets", (S32)s->successes);
    event(log, "failures", (S32)s->failures);
    event(log, "malformed", (S32)s->malformed);
}
