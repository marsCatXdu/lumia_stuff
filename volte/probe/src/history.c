/* Read retained controls for 0.3 or the last call report for 0.39.
 * Search only this package's LocalState. Never copy previous text to the UI. */
#include "platform.h"

typedef struct {
    U32 attributes, created[2], accessed[2], write_lo, write_hi;
    U32 size_hi, size_lo, reserved[2];
    Wide filename[260], alternate[14];
} FindData;
_Static_assert(__builtin_offsetof(FindData, filename) == 44, "WIN32_FIND_DATAW");
WIN Handle FindFirstFileExW(const Wide *, U32, FindData *, U32, void *, U32);
WIN U32 FindNextFileW(Handle, FindData *);
WIN U32 FindClose(Handle);
WIN U32 ReadFile(Handle, void *, U32, U32 *, void *);

static char buffer[8193];
static FindData info;
static Wide path[PATH_CAP];

static int matches(const Wide *name) {
    const Wide *mask = L"LumiaQmiProbe-????????.txt";
    for (; *mask; ++mask, ++name) {
        if (*mask == '?') {
            if (!((*name >= '0' && *name <= '9') || (*name >= 'a' && *name <= 'f')))
                return 0;
        } else if (*name != *mask) return 0;
    }
    return *name == 0;
}

static int equal(const char *s, const char *literal) {
    while (*s && *literal && *s == *literal) { ++s; ++literal; }
    return *s == *literal;
}

static U32 field(const char *line, const char *prefix) {
    while (*prefix) if (*line++ != *prefix++) return UNKNOWN;
    if (!*line) return UNKNOWN;
    U32 value = 0;
    while (*line) {
        if (*line < '0' || *line > '9') return UNKNOWN;
        value = value * 10 + (U32)(*line++ - '0');
        if (value > 65535) return UNKNOWN;
    }
    return value;
}

#if STATUS_PROBE == 39
static const char *const keys[REC_COUNT]={
    "armed=", "requested=", "dial_state=", "qmi=", "dial_why=", "ms=",
    "state=", "kind=", "mode=", "setup=", "alert=", "ip=", "talk=",
    "ended=", "why=", "stop=", "empty=", "check=", "exit_code=",
    "hidden=", "gap=", "elapsed="
};
static const U32 maximum[REC_COUNT]={
    1,1,4,65535,65535,65535,10,11,7,1,1,1,1,1,65535,2,1,1,15,1,65535,65535
};
/* Interrupted writes leave a usable prefix. Always label partial reports.
 * No previous value is ever copied to the current trial. */
static int parse_call(U32 size,CallRecord *r) {
    r->complete=0;
    for (U32 i=0;i<REC_COUNT;++i) r->field[i]=UNKNOWN;
    for (U32 pos=0;pos<size;) {
        U32 start=pos;
        char *line=buffer+pos;
        while (pos<size && buffer[pos] && buffer[pos]!='\n') ++pos;
        if (pos>=size || pos==start || !buffer[pos] || buffer[pos-1]!='\r')
            return start!=0;
        buffer[pos-1]=0;
        ++pos;
        if (!start) {
            if (equal(line,"LumiaQmiProbe 0.38 | manual LTE call | status only")) r->version=38;
            else if (equal(line,"LumiaQmiProbe 0.39 | manual LTE call | status only")) r->version=39;
            else return 0;
        } else if (equal(line,"[end]")) {
            r->complete=pos==size && r->field[REC_EXIT]!=UNKNOWN;
            return 1;
        } else for (U32 i=0;i<REC_COUNT;++i) {
            if (r->version==38 && i!=REC_REQUESTED && i!=REC_DIAL &&
                i!=REC_EMPTY && i!=REC_CHECK && i!=REC_EXIT) continue;
            U32 v=field(line,keys[i]);
            if (v<=maximum[i]) { r->field[i]=v; break; }
            /* A final inconclusive summary supersedes a provisional row. */
            if (v==UNKNOWN && (i==REC_STATE || i==REC_KIND || i==REC_MODE)) {
                const char *a=line,*b=keys[i];
                while (*b && *a==*b) { ++a; ++b; }
                if (!*b && equal(a,"-1")) { r->field[i]=UNKNOWN; break; }
            }
        }
    }
    return 1;
}
#else
static int parse(U32 size, Outcome *out) {
    U32 stage = 0, slot = UNKNOWN, result = UNKNOWN, seen = 0;
    for (U32 pos = 0; pos < size;) {
        char *line = buffer + pos;
        while (pos < size && buffer[pos] != '\n' && buffer[pos] != '\0') ++pos;
        if (pos == size || !buffer[pos] || pos == 0 || buffer[pos-1] != '\r') return 0;
        buffer[pos-1] = 0;
        ++pos;
        if (stage == 0) {
            if (!equal(line, "LumiaQmiProbe 0.1 | WP8.1 ARM | GET only | decimal")) return 0;
            stage = 1;
        } else if (stage == 1) {
            if (equal(line, "[queries]")) stage = 2;
        } else if (equal(line, "[end]")) {
            return pos == size && seen == 7;
        } else if (equal(line, "NAS") || equal(line, "VOICE") || equal(line, "WDS")) {
            slot = *line == 'N' ? 0 : *line == 'V' ? 1 : 2;
            result = UNKNOWN;
        } else if (equal(line, "IMS") || equal(line, "IMSA") || equal(line, "[summary]")) {
            slot = UNKNOWN;
        } else if (slot < 3) {
            U32 v = field(line, "qmi_result=");
            if (v != UNKNOWN) result = v;
            U32 code = field(line, "qmi_error=");
            if (code == UNKNOWN) continue;
            if (result > 1 || (!result && code) || (seen & (1u << slot))) return 0;
            out[slot].state = result ? REJECTED : ACCEPTED;
            out[slot].code = (S32)code;
            seen |= 1u << slot;
            slot = UNKNOWN;
        }
    }
    return 0;
}

#endif

void previous_report(Run *app) {
    U32 n = 0;
    while (n < PATH_CAP && app->folder[n]) { path[n] = app->folder[n]; ++n; }
    if (!n || n + 28 > PATH_CAP) return;
    if (path[n-1] != '\\') path[n++] = '\\';
    const Wide *mask = L"LumiaQmiProbe-????????.txt";
    for (U32 i = 0; i <= 26; ++i) path[n+i] = mask[i];
    Handle find = FindFirstFileExW(path, 1, &info, 0, 0, 0);
    if (find == BAD) return;
#if STATUS_PROBE == 39
    CallRecord *old=&app->last;
    U32 limit=4096;
#else
    Previous *old = &app->previous;
    U32 limit=64;
#endif
    U32 checked = 0;
    do {
        if ((info.attributes & 0x410) || info.size_hi || !info.size_lo ||
            info.size_lo >= sizeof(buffer) || !matches(info.filename)) continue;
#if STATUS_PROBE == 39
        if (old->version && (info.write_hi < old->write_hi ||
#else
        if (old->present && (info.write_hi < old->write_hi ||
#endif
            (info.write_hi == old->write_hi && info.write_lo <= old->write_lo))) continue;
        for (U32 i = 0; i <= 26; ++i) path[n+i] = info.filename[i];
        Handle f = CreateFileW(path, 0x80000000u, 1, 0, 3, 0x80, 0);
        if (f == BAD) continue;
        U32 count = 0;
        U32 ok = ReadFile(f, buffer, info.size_lo, &count, 0);
        CloseHandle(f);
#if STATUS_PROBE == 39
        CallRecord current;
        if (!ok || count!=info.size_lo || !parse_call(count,&current)) continue;
        old->version=current.version;
        old->complete=current.complete;
        for (U32 i=0;i<REC_COUNT;++i) old->field[i]=current.field[i];
#else
        Outcome controls[3];
        if (!ok || count != info.size_lo || !parse(count, controls)) continue;
        for (U32 i = 0; i < 3; ++i) {
            old->controls[i].state = controls[i].state;
            old->controls[i].code = controls[i].code;
        }
        for (U32 i = 0; i < 8; ++i) old->id[i] = info.filename[14+i];
        old->present = 1;
#endif
        old->write_hi = info.write_hi;
        old->write_lo = info.write_lo;
    } while (++checked < limit && FindNextFileW(find, &info));
    FindClose(find);
}
