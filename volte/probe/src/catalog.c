/* RM-892 WP8.1 driver discovery only. No QMI service client or packet I/O. */
#include "platform.h"

enum { QMUX_VERSION = 0x12418, IPC_LOOKUP = 0x122008, NOT_FOUND = 1168, INVALID_DATA = 13 };

#if STATUS_PROBE == 7
/* IMS DCM (0x302) is an IPC service only. Never narrow it to an 8-bit ID. */
#define ENTRIES(X) \
    X(IMS,   0x12, 1) X(IMSA,  0x21, 1) X(RTP,   0x28, 1) X(DCM, 0x302, 1) \
    X(DSD,   0x2a, 1) X(PDC,   0x24, 1) X(VOICE, 0x09, 2) X(NAS,  0x03, 1) \
    X(WMS,   0x05, 1) X(WDS,   0x01, 1) X(DMS,   0x02, 1)
#define WIDE_(x) L##x
#define NAME(name, id, major) WIDE_(#name),
#define SERVICE(name, id, major) {id, major},
const Wide *const catalog_names[CATALOG_COUNT] = { ENTRIES(NAME) };
static const struct { U32 id, major; } services[] = { ENTRIES(SERVICE) };
_Static_assert(sizeof(services)/sizeof(services[0]) == CATALOG_COUNT, "catalog size");
#endif

typedef struct { U32 service, version_instance, node, port; } Entry;
typedef struct { U32 total, returned; Entry entries[MAX_ENDPOINTS]; } Servers;
_Static_assert(sizeof(Servers) == 136, "RM-892 IPC lookup result");

/* Fresh synchronous handles on the worker thread. No device writes.
 * Preserve Windows error codes separately from negative directory lookups. */
static U32 failure(void) {
    U32 err = GetLastError();
    return err ? err : INVALID_DATA;
}

static Handle device(const Wide *path, U32 *error) {
    Handle h = CreateFileW(path, 0x80000000u, 3, 0, 3, 0x80, 0);
    if (h == BAD) *error = failure();
    return h;
}

#if STATUS_PROBE == 7
static U32 version(U32 sid, CatalogRow *row) {
    if (sid > 0xff) { row->qm_skip = 1; return 0; }
    U32 err = 0, size = 0, input[2] = {sid, 0}; /* first QMUX link */
    U16 pair[2] = {0,0};
    Handle h = device(L"\\\\.\\QMUX\\QmuxDevice", &err);
    if (h == BAD) return err;
    U32 ok = DeviceIoControl(h, QMUX_VERSION, input, sizeof(input),
                             pair, sizeof(pair), &size, 0);
    if (!ok) err = failure();
    if (!CloseHandle(h) && !err) err = failure();
    if (err) return err;
    if (size != sizeof(pair) || (!pair[0] && pair[1])) return INVALID_DATA;
    row->major = pair[0]; row->minor = pair[1];
    return 0;
}
#endif

U32 read_nodes(U32 sid, U32 major, CatalogRow *row) {
    U32 err = 0, size = 0, input[4] = {sid, major, major ? 0xffu : 0u, MAX_ENDPOINTS};
    Servers matches;
    Handle h = device(L"\\\\.\\IPC", &err);
    if (h == BAD) return err;
    U32 ok = DeviceIoControl(h, IPC_LOOKUP, input, sizeof(input),
                             &matches, sizeof(matches), &size, 0);
    if (!ok) err = failure();
    if (!CloseHandle(h)) return failure();
    if (!ok) return err == NOT_FOUND ? 0 : err;
    if (size < 8 || matches.returned > MAX_ENDPOINTS ||
        matches.returned != (matches.total > MAX_ENDPOINTS ? MAX_ENDPOINTS : matches.total) ||
        size != 8 + sizeof(Entry)*matches.returned) return INVALID_DATA;
    for (U32 i=0; i<matches.returned; ++i) {
        const Entry *p = &matches.entries[i];
        if (p->service != sid || (major && (p->version_instance & 0xff) != major) ||
            p->node == UNKNOWN) return INVALID_DATA;
    }
    row->count = matches.total;
    if (row->count) {
        row->node = matches.entries[0].node;
        row->ipc_major = matches.entries[0].version_instance & 0xff;
    }
    return 0;
}

#if STATUS_PROBE == 7
U32 read_catalog(Log log, Catalog *out) {
    U32 errors = 0, controls = 0, found = 0;
    for (U32 i=0; i<CATALOG_COUNT; ++i) {
        U32 id = services[i].id;
        CatalogRow *r = &out->rows[i];
        for (U32 j=0; j<sizeof(*r); ++j) ((volatile Byte *)r)[j] = 0;
        event(log, "service", (S32)id);
        r->qm_error = version(id, r);
        r->ipc_error = read_nodes(id, services[i].major, r);
        if (r->qm_skip) log("qmux_skipped");
        else if (r->qm_error) event(log, "qmux_error", (S32)r->qm_error);
        else {
            event(log, "qmux_major", (S32)r->major);
            event(log, "qmux_minor", (S32)r->minor);
            if (id == 3 && r->major == 1) ++controls;
        }
        if (r->ipc_error) event(log, "ipc_error", (S32)r->ipc_error);
        else {
            event(log, "ipc_count", (S32)r->count);
            if (r->count) {
                event(log, "ipc_first_node", (S32)r->node);
                if (id == 0x12 || id == 0x21) ++controls;
            }
        }
        if (r->qm_error || r->ipc_error) ++errors;
        if (r->major || r->count) ++found;
    }
    event(log, "positive_rows", (S32)found);
    event(log, "controls", (S32)controls);
    if (!found) return 12;
    return errors || controls < 3 ? 1 : 0;
}
#endif
