#ifndef LUMIA_PROBE_H
#define LUMIA_PROBE_H

typedef unsigned char Byte;
typedef unsigned int U32;
typedef int S32;
typedef unsigned short U16;
typedef struct { U32 words[5]; } Endpoint;

/* 32-bit v4 QMI IDL service object. Only the header is needed for lookup,
 * open and raw QMI. No generated message tables or IDL encoder are used. */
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

typedef struct {
    enum { SKIPPED, TRANSPORT, MALFORMED, REJECTED, ACCEPTED } state;
    S32 code;
} Outcome;

typedef struct {
    Outcome ims[2], imsa[2];
    U32 listed, opened, replies, successes, failures, malformed;
    U32 dms_ok, ims_visible, imsa_visible;
    U32 voice_status, voice_rat, registered, reg_status, volte;
    S32 dms_list, ims_list, imsa_list;
    S32 first_open_error, first_transport_error;
    U32 first_qmi_error;
} Summary;

typedef void (*Log)(const char *line);
void probe(const Client *api, Log log, Summary *out);
void event(Log log, const char *label, S32 value);
#define UNKNOWN 0xffffffffu
#define MAX_REPLY 16384u
#define TIMEOUT_MS 2000u
#endif
