#ifndef LUMIA_PROFILE_CHECK_H
#define LUMIA_PROFILE_CHECK_H
#include "probe.h"

typedef struct {
    Outcome status, system, list;
    U32 link, lte, count;
} WdsSide;

typedef struct {
    WdsSide control, primary;
    Outcome gpp, first_error;
    U32 baseline, equal, read, missing, matches, disabled, placeholders, capped;
    U32 opened, closed;
    S32 release_error;
} ProfileCheck;

U32 check_profiles(const Client *api, Log log, ProfileCheck *s);
#endif
