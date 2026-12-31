#ifndef LUMIA_HOST_H
#define LUMIA_HOST_H
#include "catalog.h"

typedef struct { U32 issued, aborted, error; } Notification;
typedef struct {
    U32 attempted, session, error, requirements, result, found, close;
} Candidate;
typedef struct {
    CatalogRow directory[3];
    U32 open_error;
    Notification wait[2];
    U32 load_error, init;
    Candidate cm[4];
} Host;

U32 check_host(Log log, Host *out);
#endif
