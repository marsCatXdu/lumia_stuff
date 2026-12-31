/* Single-run QMI diagnostic. No arbitrary request or payload interface. */
#include "probe.h"

typedef struct {
    const char *name;
    Service service;
    U16 queries[MAX_READS];
} Target;

/* Fixed allowlists. No provisioning or Dial commands.
 * Service IDs, protocol majors, message numbers, and TLVs are independent. */
static const Target targets[SERVICE_COUNT] = {
#if STATUS_PROBE == 6
    /* 22 requests or cancels indications only for this IMSA client. */
    [NAS]  = {"NAS",  {4, 1, 0x03, MAX_REPLY, {0}}, {0x4d}},
    [IMSA] = {"IMSA", {4, 1, 0x21, MAX_REPLY, {0}}, {0x20,0x21,0x22,0x20,0x21,0x22}}
#elif STATUS_PROBE == 5
    /* One client per service. The two readiness controls bracket WMS 48/4A. */
    [NAS]   = {"NAS",   {4, 1, 0x03, MAX_REPLY, {0}}, {0x4d, 0x24, 0x73}},
    [VOICE] = {"VOICE", {4, 2, 0x09, MAX_REPLY, {0}}, {0x41, 0x41}},
    [IMS]   = {"IMS",   {4, 1, 0x12, MAX_REPLY, {0}}, {0x29, 0x37}},
    [IMSA]  = {"IMSA",  {4, 1, 0x21, MAX_REPLY, {0}}, {0x20, 0x21}},
    [WMS]   = {"WMS",   {4, 1, 0x05, MAX_REPLY, {0}}, {0x5c, 0x48, 0x4a, 0x5c}}
#elif STATUS_PROBE == 4
    /* 0.4 has exactly nine empty GETs, one client per service. */
    [NAS]   = {"NAS",   {4, 1, 0x03, MAX_REPLY, {0}}, {0x4d, 0x24}},
    [WDS]   = {"WDS",   {4, 1, 0x01, MAX_REPLY, {0}}, {0x22, 0x85}},
    [IMSA]  = {"IMSA",  {4, 1, 0x21, MAX_REPLY, {0}}, {0x20, 0x21}},
    [WMS]   = {"WMS",   {4, 1, 0x05, MAX_REPLY, {0}}, {0x48, 0x4a, 0x51}}
#else
    [DMS]   = {"DMS",   {4, 1, 0x02, MAX_REPLY, {0}}, {0x23}},
    [NAS]   = {"NAS",   {4, 1, 0x03, MAX_REPLY, {0}}, {0x4d, 0x73, 0x34}},
    [VOICE] = {"VOICE", {4, 2, 0x09, MAX_REPLY, {0}}, {0x1e, 0x41, 0x41, 0x41}},
    [WDS]   = {"WDS",   {4, 1, 0x01, MAX_REPLY, {0}}, {0x1e, 0x22, 0x2d}},
    [IMS]   = {"IMS",   {4, 1, 0x12, MAX_REPLY, {0}}, {0x25, 0x26, 0x29, 0x37, 0x1e, 0x31, 0x34}},
    [IMSA]  = {"IMSA",  {4, 1, 0x21, MAX_REPLY, {0}}, {0x20, 0x21, 0x1e}}
#endif
};
#define COUNT(a) (sizeof(a) / sizeof((a)[0]))
static Byte reply[MAX_REPLY];
static Endpoint endpoints[SERVICE_COUNT][MAX_ENDPOINTS];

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

/* The 925 WDS aggregates start with a one-byte count, maximum 20.
 * A missing list is unknown. A present empty list has count zero. */
static void proxy_count(Log log, Field f, U32 width, const char *key, U32 *out) {
    if (!f.ptr) return;
    if (!f.size || f.ptr[0] > 20 || f.size != 1u + width * f.ptr[0]) {
        log("unexpected_proxy_list");
        return;
    }
    *out = f.ptr[0];
    event(log, key, (S32)*out);
}

/* Return only a local match bit. Keep absence distinct from mismatch. */
static void apn_match(Log log, Field apn, const char *key, U32 *out) {
    if (!apn.size || apn.size > 150) return;
    const Byte *p = apn.ptr;
    *out = apn.size == 3 && (p[0] | 32) == 'i' &&
           (p[1] | 32) == 'm' && (p[2] | 32) == 's';
    event(log, key, (S32)*out);
}

static void bearer(Log log, const Field *fields, Summary *s) {
    apn_match(log, fields[0x14], "wds_apn_equals_ims", &s->apn_ims);
    scalar(log, "wds_pcscf_using_pco", fields[0x22], 1, &s->pco);
    scalar(log, "wds_im_cn", fields[0x2c], 1, &s->im_cn);
    proxy_count(log, fields[0x23], 4, "wds_pcscf4_count", &s->proxies4);
    proxy_count(log, fields[0x2e], 16, "wds_pcscf6_count", &s->proxies6);
}

/* Zero-based domain, TTY, combined. Only 0.3 has a leading capability GET. */
static U32 voice_slot(U32 index) {
#if STATUS_PROBE == 5
    return index;
#else
    return index - 1;
#endif
}

/* Retain only selected numeric fields. Do not print network identifiers,
 * revision strings, location, free-text errors or raw modem data. */
static int decode(Log log, U32 group, U32 k, U32 size, Summary *s, Route *r) {
    U32 msg = targets[group].queries[k];
    Outcome *out = &r->reads[k];
    Field fields[0x39];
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
        /* The settings service may return a second status. Treat it as
         * unclassified unless the standard result indicates a cause code. */
        if (group == IMS && msg != 0x1e && fields[0x10].size == 1) {
            out->has_detail = 1;
            out->detail = *fields[0x10].ptr;
            event(log, "ims_error_tlv16", (S32)out->detail);
        }
        ++s->failures;
        return 1;
    }
    out->state = ACCEPTED;
    ++s->successes;
    if (group == NAS && msg == 0x4d) {
        Field lte = fields[0x14];
        if (lte.size == 3) {
            s->lte = *lte.ptr;
            event(log, "nas_lte_service", (S32)s->lte);
        }
        scalar(log, "nas_lte_voice_support", fields[0x21], 1, &s->lte_voice);
        scalar(log, "nas_lte_ims_voice_available", fields[0x29], 1, &s->lte_ims);
        scalar(log, "nas_lte_voice_domain", fields[0x2a], 4, &s->lte_domain);
        scalar(log, "nas_lte_sms_domain", fields[0x38], 4, &s->lte_sms);
    } else if (group == NAS && msg == 0x24) {
        /* Only read the three state enums. Do not retain radio or PLMN lists. */
        Field f = fields[1];
        if (f.size >= 5 && f.size == 5u + f.ptr[4]) {
            s->reg = f.ptr[0]; s->cs = f.ptr[1]; s->ps = f.ptr[2];
            event(log, "network_registration", (S32)s->reg);
            event(log, "cs_attach", (S32)s->cs);
            event(log, "ps_attach", (S32)s->ps);
        }
    } else if (group == NAS && msg == 0x34) {
        scalar(log, "nas_service_domain_preference", fields[0x18], 4, &s->service_pref);
    } else if (group == NAS && msg == 0x73) {
        /* One radio interface byte followed by a little-endian 64-bit mask.
         * Retain only the two defined call type bits. */
        Field f = fields[0x10];
        if (f.size == 9) {
            s->rat = f.ptr[0];
            s->prefer_voice = f.ptr[1] & 1;
            s->prefer_sms = (f.ptr[1] >> 1) & 1;
            event(log, "nas_preference_rat", (S32)s->rat);
            event(log, "nas_prefer_ims_voice", (S32)s->prefer_voice);
            event(log, "nas_prefer_ims_sms", (S32)s->prefer_sms);
        } else if (f.ptr) event(log, "unexpected_width", (S32)f.size);
    } else if (msg == 0x1e) {
        Field f = fields[0x10];
        if (group == VOICE) support(log, f, 0x20, "voice_dial_advertised");
        if (group == WDS) support(log, f, 0x2d, "wds_get_current_settings_advertised");
        if (group == IMS) {
            support(log, f, 0x29, "ims_voip_get_advertised");
            support(log, f, 0x37, "ims_qipcall_get_advertised");
        }
        if (group == IMSA) {
            support(log, f, 0x20, "imsa_registration_get_advertised");
            support(log, f, 0x21, "imsa_services_get_advertised");
        }
    } else if (group == VOICE && msg == 0x41) {
        U32 slot = voice_slot(k);
        if (slot >= COUNT(s->preference)) return 0;
        /* Only the presence of a correctly sized TTY reply matters. */
        if (!fields[0x13].ptr || fields[0x13].size == 1) {
            s->tty_field[slot] = fields[0x13].ptr != 0;
            event(log, "tty_field_present", (S32)s->tty_field[slot]);
        }
        scalar(log, "voice_domain_preference", fields[0x17], 1, &s->preference[slot]);
    } else if (group == WDS && msg == 0x22) {
        if (fields[1].size == 1 || fields[1].size == 2) {
            s->packet_status = *fields[1].ptr;
            event(log, "wds_connection_status", (S32)s->packet_status);
        }
    } else if (group == WDS && msg == 0x2d) {
        bearer(log, fields, s);
    } else if (group == WDS && msg == 0x85) {
        /* LTE attach context is separate from WDS Get Runtime Settings. */
        apn_match(log, fields[0x10], "attach_apn_equals_ims", &s->attach_ims);
        scalar(log, "attach_ip_type", fields[0x11], 1, &s->ip_type);
        scalar(log, "ota_attach", fields[0x12], 1, &s->ota);
#if STATUS_PROBE == 5
    } else if (group == WMS && msg == 0x5c) {
        /* 0x10 only indicates a subscription to readiness events. 0x11 is
         * the actual readiness enum. Ignore reserved and malformed values. */
        Field status = fields[0x11];
        U32 slot = k == 0 ? 0 : 1;
        if (status.size == 4 && le32(status.ptr) <= 3) {
            s->sms_ready[slot] = le32(status.ptr);
            event(log, slot ? "sms_ready_after" : "sms_ready_before",
                  (S32)s->sms_ready[slot]);
        } else if (status.ptr) log("unusable_sms_ready");
#endif
    } else if (group == WMS && msg == 0x48) {
        /* Raw optional fields stay independent. No inference about voice. */
        scalar(log, "wms_registered", fields[0x10], 1, &s->wms_registered);
        Field transport = fields[0x11];
        if (transport.size == 2) {
            s->wms_type = transport.ptr[0];
            s->wms_cap = transport.ptr[1];
            event(log, "wms_transport", (S32)s->wms_type);
            event(log, "wms_format", (S32)s->wms_cap);
        } else if (transport.ptr) event(log, "unexpected_width", (S32)transport.size);
    } else if (group == WMS && msg == 0x4a) {
        scalar(log, "wms_network", fields[0x10], 1, &s->wms_network);
    } else if (group == WMS && msg == 0x51) {
        scalar(log, "sms_lte_preference", fields[0x10], 1, &s->sms_pref);
    } else if (group == IMS && msg == 0x37) {
        scalar(log, "ims_volte_enabled", fields[0x13], 1, &r->volte);
    } else if (group == IMSA && msg == 0x20) {
        scalar(log, "imsa_registered_legacy", fields[0x10], 1, &r->registered);
        scalar(log, "imsa_registration_status", fields[0x12], 4, &r->reg_status);
        scalar(log, "imsa_registration_rat", fields[0x14], 4, 0);
    } else if (group == IMSA && msg == 0x21) {
        scalar(log, "imsa_sms_status", fields[0x10], 4, 0);
        scalar(log, "imsa_voice_status", fields[0x11], 4, &r->voice_status);
        scalar(log, "imsa_voice_rat", fields[0x14], 4, &r->voice_rat);
    }
    return 1;
}

static void query(const Client *api, Log log, Summary *s, void *handle,
                  U32 group, Route *r, U32 k) {
    Outcome *out = &r->reads[k];
    U32 size = 0, msg = targets[group].queries[k];
#if STATUS_PROBE == 6
    /* Request local registration-status and service-status notifications.
     * No IMS settings service, APN, authentication, or call requests. */
    Byte selector[8] = {0x10,1,0,0, 0x11,1,0,0};
    U32 len = 0;
    if (group == IMSA && msg == 0x22) {
        selector[3] = selector[7] = k == 2;
        len = sizeof(selector);
        event(log, "indications_enable", selector[3]);
    }
#elif STATUS_PROBE == 4
    Byte ignored = 0, *selector = &ignored;
    U32 len = 0;
#else
    /* GET-only inclusion flags. Keep the TTY selector first in the
     * combined request, matching the stock Qualcomm encoder. */
    Byte voice[8] = {0x13, 1, 0, 1, 0x18, 1, 0, 1};
    /* Current bearer only. Bits 3, 10, 11, 16 ask for APN, PCO flag,
     * P-CSCF address lists and IM CN. Never request authentication fields. */
    Byte runtime[7] = {0x10, 4, 0, 8, 12, 1, 0};
    Byte *selector = voice;
    U32 len = 0;
    if (group == VOICE && msg == 0x41) {
        U32 slot = voice_slot(k);
        if (slot == 0) selector += 4;
        len = slot == 2 ? 8 : 4;
        event(log, "voice_case", (S32)slot + 1);
    } else if (group == WDS && msg == 0x2d) {
        selector = runtime;
        len = sizeof(runtime);
    }
#endif
    event(log, "request", (S32)msg);
    /* The 925 client checks the request pointer even at length zero. */
    S32 rc = api->request(handle, msg, selector, len, reply, MAX_REPLY, &size, TIMEOUT_MS);
    event(log, "transport_rc", rc);
    if (rc) {
        out->state = TRANSPORT;
        out->code = rc;
        ++s->failures;
        size = MAX_REPLY; /* Clear possible partial transport output. */
    } else {
        out->bytes = size;
        event(log, "response_bytes", (S32)size);
        if (!decode(log, group, k, size, s, r)) {
            out->state = MALFORMED;
            ++s->malformed;
            log("invalid_or_missing_qmi_result");
        }
    }
    for (U32 i = 0; i < size && i < MAX_REPLY; ++i) ((volatile Byte *)reply)[i] = 0;
}

#if STATUS_PROBE == 6
static int valid_result(Outcome o) {
    return o.state == ACCEPTED || o.state == REJECTED;
}

static void monitor(const Client *api, Log log, Summary *s, void *handle, Route *r) {
    query(api,log,s,handle,IMSA,r,0);
    query(api,log,s,handle,IMSA,r,1);
    Observation *obs = &r->observation;
    obs->before_reg = r->registered; obs->before_state = r->reg_status;
    obs->before_voice = r->voice_status; obs->before_rat = r->voice_rat;
    r->registered = r->reg_status = r->voice_status = r->voice_rat = UNKNOWN;
    /* Require two well-formed results on this client before subscribing. */
    if (!valid_result(r->reads[0]) || !valid_result(r->reads[1])) return;
    query(api,log,s,handle,IMSA,r,2);
    if (r->reads[2].state == REJECTED) return;
    if (r->reads[2].state == ACCEPTED) {
        listen_for_events();
        query(api,log,s,handle,IMSA,r,3);
        query(api,log,s,handle,IMSA,r,4);
    }
    /* Also withdraw on an ambiguous timeout or malformed response. */
    query(api,log,s,handle,IMSA,r,5);
}
#endif

static void discover(const Client *api, Log log, Summary *s, U32 group) {
    const Target *t = &targets[group];
    ServiceReport *report = &s->reports[group];
    U32 n = MAX_ENDPOINTS;
    log(t->name);
    event(log, "service", (S32)t->service.id);
    event(log, "major", (S32)t->service.major);
    report->lookup = api->list(&t->service, endpoints[group], &n, &report->found);
    event(log, "list_rc", report->lookup);
    event(log, "found", (S32)report->found);
    if (report->lookup || n == 0 || n > MAX_ENDPOINTS || n > report->found) return;
    report->returned = n;
    ++s->listed;
    for (U32 j = 0; j < n; ++j) {
        const Endpoint *ep = &endpoints[group][j];
        event(log, "endpoint_index", (S32)j);
        event(log, "transport", ep->transport);
        event(log, "version", ep->version);
        event(log, "instance", ep->instance);
    }
}

/* Compare IPC with QMUX for IMS if both are listed. Never fabricate a route
 * or combine fields from different endpoints into a single result. */
static void measure(const Client *api, Log log, Summary *s, U32 group, U32 alternate) {
    ServiceReport *report = &s->reports[group];
    const Target *t = &targets[group];
    if (report->opened != alternate) return;
    for (U32 j = 0; j < report->returned; ++j) {
        const Endpoint *ep = &endpoints[group][j];
        if (alternate && ((ep->transport == 0) == (report->routes[0].transport == 0))) continue;
        void *handle = 0;
        log(t->name);
        event(log, "endpoint_index", (S32)j);
        Indication callback = 0;
        void *context = 0;
#if STATUS_PROBE == 6
        if (group == IMSA) {
            callback = on_indication;
            context = observer(alternate);
        }
#endif
        S32 rc = api->open(ep, &t->service, callback, context, 0, &handle);
        event(log, "open_rc", rc);
        if (rc || !handle) {
            if (!s->first_open_error) s->first_open_error = rc ? rc : -1;
            ++s->failures;
            continue;
        }
        Route *r = &report->routes[alternate];
        r->transport = ep->transport;
        r->instance = ep->instance;
        ++report->opened;
        ++s->opened;
#if STATUS_PROBE == 6
        if (group == IMSA) monitor(api,log,s,handle,r);
        else query(api,log,s,handle,group,r,0);
#else
        for (U32 k = 0; k < MAX_READS && t->queries[k]; ++k)
            query(api, log, s, handle, group, r, k);
#endif
        s->release_error = api->release(handle);
        event(log, "release_rc", s->release_error);
#if STATUS_PROBE == 6
        if (group == IMSA) read_observer(alternate, &r->observation, log);
#endif
        if (s->release_error) {
            ++s->failures;
            log("stopped_after_release_error");
        }
        return;
    }
}

void probe(const Client *api, Log log, Summary *s) {
    for (U32 i = 0; i < sizeof(*s); ++i) ((volatile Byte *)s)[i] = 0;
    s->lte = s->lte_voice = s->lte_ims = s->lte_domain = UNKNOWN;
    s->rat = s->prefer_voice = s->prefer_sms = s->lte_sms = s->service_pref = UNKNOWN;
    for (U32 j = 0; j < 3; ++j) s->preference[j] = s->tty_field[j] = UNKNOWN;
    s->packet_status = s->apn_ims = s->pco = s->im_cn = s->proxies4 = s->proxies6 = UNKNOWN;
    s->reg = s->cs = s->ps = s->attach_ims = s->ip_type = s->ota = UNKNOWN;
    s->wms_registered = s->wms_type = s->wms_cap = s->wms_network = s->sms_pref = UNKNOWN;
#if STATUS_PROBE == 5
    s->sms_ready[0] = s->sms_ready[1] = UNKNOWN;
#endif
    log("[discovery]");
    for (U32 i = 0; i < SERVICE_COUNT; ++i) {
        for (U32 j = 0; j < 2; ++j) {
            Route *r = &s->reports[i].routes[j];
            r->voice_status = r->voice_rat = r->registered = r->reg_status = r->volte = UNKNOWN;
        }
        if (targets[i].name) discover(api, log, s, i);
    }
    log("[queries]");
    for (U32 i = 0; i < SERVICE_COUNT && !s->release_error; ++i)
        if (targets[i].name) measure(api, log, s, i, 0);
#if STATUS_PROBE == 6
    if (!s->release_error) measure(api, log, s, IMSA, 1);
#elif !defined(STATUS_PROBE)
    if (!s->release_error) measure(api, log, s, IMS, 1);
    if (!s->release_error) measure(api, log, s, IMSA, 1);
#endif
    log("[summary]");
    event(log, "visible_services", (S32)s->listed);
    event(log, "opened_clients", (S32)s->opened);
    event(log, "qmi_replies", (S32)s->replies);
#if STATUS_PROBE == 6
    event(log, "successful_requests", (S32)s->successes);
#else
    event(log, "successful_gets", (S32)s->successes);
#endif
    event(log, "failures", (S32)s->failures);
    event(log, "malformed", (S32)s->malformed);
}
