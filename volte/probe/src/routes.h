#ifndef LUMIA_ROUTES_H
#define LUMIA_ROUTES_H

typedef struct {
    const Wide *tag;
    U32 error, group, basic;
    Wide kind;
} Selection;
typedef struct { U32 error, value; } Setting;
typedef struct {
    Selection first[5], direct[4];
    Setting toggle, status;
    U32 load_error, init, close;
} Routes;

U32 compare_routes(Log log, Routes *out);

typedef struct {
    Selection net, own, dummy;
#if STATUS_PROBE == 11
    Selection config;
    U32 apn, oem;
#endif
    U32 load_error, init, close;
} NameCheck;
U32 check_names(Log log, NameCheck *out);
#endif
