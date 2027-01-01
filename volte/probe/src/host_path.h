#ifndef LUMIA_HOST_PATH_H
#define LUMIA_HOST_PATH_H
#include "links.h"

#if STATUS_PROBE == 33
enum Readback { UNTRIED, OPEN_ERROR, SET_ERROR, GET_ERROR, SHORT_VALUE, ZERO_INDEX,
                NATIVE_INDEX, NETWORK_INDEX, BOTH_ORDERS, OTHER_INDEX };
typedef struct { U32 kind,detail; } IfRead;
typedef struct { IfRead before,after; U32 bind; } BindTrial;
#endif
typedef struct {
    Outcome runtime;
#if STATUS_PROBE == 33
    U32 p1,tables,pairs,idle,v4,matched,live,exact,spare_row;
    U32 startup,wild,close,opened,released;
    BindTrial primary,idle_test;
    IfRead first,second,back;
#else
    U32 p1,tables,pairs,idle,list,count,mapped,live;
    U32 primary_if,bind,spare_if,close,opened,released;
#endif
} HostPath;

U32 check_path(const Client *api,Log log,HostPath *s);
#endif
