#ifndef LUMIA_LINKS_H
#define LUMIA_LINKS_H
#include "probe.h"

enum { FIRST_MBB=16, MBB_COUNT=4 };
#if STATUS_PROBE == 23
typedef struct { U32 pco, v4, v6, names; } Proxies;
#endif
typedef struct {
    Outcome result[2];
    U32 present, opened, link, profile, family, im;
#if STATUS_PROBE == 23
    Proxies proxy;
#endif
#if STATUS_PROBE >= 22
    U32 transport, version;
#endif
    S32 open_error, release;
} Link;
typedef struct {
    U32 if_error, route_error, total, up, v4, v6;
#if STATUS_PROBE == 22
    U32 hardware, filter, stack_error, pairs, both_up;
#endif
} WindowsLinks;
typedef struct {
    WindowsLinks win;
    Link channel[MBB_COUNT];
    U32 listed, matched, opened, release_fail;
    S32 lookup;
} Links;

U32 read_windows_links(Log log,WindowsLinks *w);
U32 read_links(const Client *api,Log log,Links *s);
#endif
