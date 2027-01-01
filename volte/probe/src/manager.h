#ifndef LUMIA_MANAGER_H
#define LUMIA_MANAGER_H
#include "platform.h"

#if STATUS_PROBE == 12 || STATUS_PROBE == 34
/* The ARM client takes this 16-byte type by value in r0-r3. */
typedef struct { U32 part[4]; } CmType;
_Static_assert(sizeof(CmType)==16,"CM type");
#endif
#if STATUS_PROBE != 12 && STATUS_PROBE != 34
/* Fixed selectors and temporary session criteria shared across builds. */
static const Wide *const names[]={
    L"Internet",L"IMS-probe.invalid-v4",L"IMS-ims-v4",L"IMS-ims-v6"
};
static const U32 criteria[]={4,1,3,2,1};
#endif

static U32 cm_error(void) {
    U32 e=GetLastError();
    return e ? e : 13;
}

typedef struct {
    U32 (*init)(void);
    void (*deinit)(void);
#if STATUS_PROBE == 12
    U32 (*list)(CmType,void *,U32 *);
#else
#if STATUS_PROBE == 34
    U32 (*list)(CmType,void *,U32 *);
    U32 (*config)(const Wide *,void *,U32 *);
    U32 (*add)(const Wide *,const void *,U32);
    U32 (*remove)(const Wide *);
    U32 (*timeout)(Handle,U32);
    U32 (*next)(Handle,Handle *);
    U32 (*details)(Handle,void *,U32 *,U32);
    U32 (*acquire)(Handle);
    U32 (*release)(Handle);
#endif
    Handle (*create)(void);
    U32 (*requirements)(Handle,const U32 *,U32);
    U32 (*first)(Handle,const Wide *,U32,Handle *);
    U32 (*close)(Handle);
#if STATUS_PROBE >= 9 && STATUS_PROBE <= 11
    U32 (*details)(Handle,void *,U32 *,U32);
    U32 (*named)(const Wide *,void *,U32 *);
#endif
#endif
#if STATUS_PROBE == 11 || STATUS_PROBE == 12
    U32 (*config)(const Wide *,void *,U32 *);
#endif
} Manager;

static U32 load_manager(Manager *api) {
    Wide path[PATH_CAP];
    static const Wide name[]=L"\\CmNet.dll";
    U32 n=GetSystemDirectoryW(path,PATH_CAP);
    if (!n) return cm_error();
    if (n>PATH_CAP-sizeof(name)/sizeof(*name)) return 122;
    for (U32 i=0;i<sizeof(name)/sizeof(*name);++i) path[n+i]=name[i];
    Handle dll=LoadLibraryExW(path,0,0);
    if (!dll) return cm_error();
#define RESOLVE(field,sym) do { \
    api->field=(__typeof__(api->field))GetProcAddress(dll,#sym); \
    if (!api->field) return cm_error(); \
} while (0)
    RESOLVE(init,CmApiInit);
    RESOLVE(deinit,CmApiDeinit);
#if STATUS_PROBE == 12
    RESOLVE(list,CmEnumConnectionsConfigByType);
#else
#if STATUS_PROBE == 34
    RESOLVE(list,CmEnumConnectionsConfigByType);
    RESOLVE(config,CmGetConnectionConfig);
    RESOLVE(add,CmAddConnectionConfig);
    RESOLVE(remove,CmDeleteConnectionConfig);
    RESOLVE(timeout,CmSetAcquireTimeout);
    RESOLVE(next,CmGetNextCandidateConnection);
    RESOLVE(details,CmGetConnectionDetailsByHandleWithDetailsLevel);
    RESOLVE(acquire,CmAcquireConnection);
    RESOLVE(release,CmReleaseConnection);
#endif
    RESOLVE(create,CmCreateSession);
    RESOLVE(requirements,CmSetRequirements);
    RESOLVE(first,CmGetFirstCandidateConnection);
    RESOLVE(close,CmCloseSession);
#if STATUS_PROBE >= 9 && STATUS_PROBE <= 11
    RESOLVE(details,CmGetConnectionDetailsByHandleWithDetailsLevel);
    RESOLVE(named,CmGetConnectionDetailsByName);
#endif
#endif
#if STATUS_PROBE == 11 || STATUS_PROBE == 12
    RESOLVE(config,CmGetConnectionConfig);
#endif
#undef RESOLVE
    return 0;
}

#endif
