#ifndef LUMIA_PROBE_H
#define LUMIA_PROBE_H

typedef unsigned char Byte;
typedef unsigned int U32;
typedef int S32;
typedef unsigned short U16;
/* Only the first three bytes of qmi_service_info are reported. */
typedef struct { Byte transport, version, instance, reserved; U32 opaque[4]; } Endpoint;
_Static_assert(sizeof(Endpoint) == 20, "925 QCCI endpoint size");

/* The 32-bit v4 service header is used for discovery and raw QMI only. */
typedef struct {
    U32 library, major, id, max_message;
    U32 unused[8];
} Service;

typedef struct {
    S32 (*list)(const Service *, Endpoint *, U32 *, U32 *);
    S32 (*open)(const Endpoint *, const Service *, void *, void *, void *, void **);
    S32 (*get)(void *, U32, void *, U32, void *, U32, U32 *, U32);
    S32 (*release)(void *);
} Client;

#define UNKNOWN 0xffffffffu
#define MAX_REPLY 16384u
#define TIMEOUT_MS 2000u
#define MAX_ENDPOINTS 8
#define MAX_READS 7
enum { DMS, NAS, VOICE, WDS, IMS, IMSA, WMS, SERVICE_COUNT };

typedef struct {
    enum { SKIPPED, TRANSPORT, MALFORMED, REJECTED, ACCEPTED } state;
    S32 code;
    U32 bytes, has_detail, detail;
} Outcome;

typedef struct {
    Outcome reads[MAX_READS];
    U32 transport, instance;
    U32 voice_status, voice_rat, registered, reg_status, volte;
} Route;

typedef struct {
    S32 lookup;
    U32 found, returned, opened;
    Route routes[2];
} ServiceReport;

typedef struct {
    ServiceReport reports[SERVICE_COUNT];
    U32 listed, opened, replies, successes, failures, malformed;
    U32 lte, lte_voice, lte_ims, lte_domain;
    U32 rat, prefer_voice, prefer_sms, lte_sms, service_pref;
    U32 preference[3], tty_field[3];
    U32 packet_status, apn_ims, pco, im_cn, proxies4, proxies6;
    U32 reg, cs, ps, attach_ims, ip_type, ota;
    U32 wms_registered, wms_type, wms_cap, wms_network, sms_pref;
#if STATUS_PROBE == 5
    U32 sms_ready[2];
#endif
    S32 first_open_error, release_error;
} Summary;

typedef void (*Log)(const char *line);
void probe(const Client *api, Log log, Summary *out);
void event(Log log, const char *label, S32 value);
#endif
