#ifndef LUMIA_HOST_PATH_H
#define LUMIA_HOST_PATH_H
#include "links.h"

typedef struct {
    Outcome runtime;
    U32 p1,tables,pairs,idle,list,count,mapped,live;
    U32 primary_if,bind,spare_if,close,opened,released;
} HostPath;

U32 check_path(const Client *api,Log log,HostPath *s);
#endif
