#ifndef PROBE_PLATFORM_H
#define PROBE_PLATFORM_H
#include "probe.h"
typedef void *Handle;
typedef U16 Wide;
#define WIN __declspec(dllimport)
#define BAD ((Handle)(unsigned long)0xffffffffu)
#define PATH_CAP 512
WIN U32 GetLastError(void);
WIN U32 CloseHandle(Handle);
WIN void ExitProcess(U32);
WIN void OutputDebugStringA(const char *);
WIN U32 GetModuleFileNameW(Handle, Wide *, U32);
WIN U32 GetSystemDirectoryW(Wide *, U32);
WIN Handle LoadLibraryExW(const Wide *, Handle, U32);
WIN void *GetProcAddress(Handle, const char *);
WIN Handle CreateFileW(const Wide *, U32, U32, void *, U32, U32, Handle);
WIN U32 DeviceIoControl(Handle, U32, const void *, U32, void *, U32, U32 *, void *);
WIN U32 WriteFile(Handle, const void *, U32, U32 *, void *);
WIN U32 FlushFileBuffers(Handle);
WIN U32 GetTickCount(void);
WIN U32 GetTempPathW(U32, Wide *);
WIN Handle CreateThread(void *, U32, U32 (*)(void *), void *, U32, U32 *);
WIN U32 WaitForSingleObject(Handle, U32);
WIN void Sleep(U32);

typedef struct {
    Outcome controls[3]; /* 0.1 NAS, VOICE, WDS */
    U32 present, write_hi, write_lo;
    Wide id[9];
} Previous;

#if STATUS_PROBE == 7 || STATUS_PROBE == 8 || STATUS_PROBE == 17 || STATUS_PROBE == 18
#include "catalog.h"
#endif
#if STATUS_PROBE == 40
#include "ims_registration.h"
#elif STATUS_PROBE >= 36
#include "lte_trial.h"
#if STATUS_PROBE == 39
#include "call_record.h"
#endif
#elif STATUS_PROBE == 35
#include "call_watch.h"
#elif STATUS_PROBE == 34
#include "paired.h"
#elif STATUS_PROBE >= 32
#include "host_path.h"
#elif STATUS_PROBE == 31
#include "paired.h"
#elif STATUS_PROBE == 30
#include "secondary.h"
#elif STATUS_PROBE == 29
#include "profile_check.h"
#elif STATUS_PROBE >= 24
#include "session.h"
#elif STATUS_PROBE == 23
#include "active.h"
#elif STATUS_PROBE >= 21
#include "links.h"
#elif STATUS_PROBE == 20
#include "wds.h"
#include "profiles.h"
#include "radio.h"
#elif STATUS_PROBE == 19
#include "status_pair.h"
#elif STATUS_PROBE == 17 || STATUS_PROBE == 18
#include "watch.h"
#elif STATUS_PROBE == 8
#include "host.h"
#elif STATUS_PROBE >= 13 && STATUS_PROBE <= 16
#include "radio.h"
#elif STATUS_PROBE == 12
#include "wds.h"
#include "roles.h"
#include "inventory.h"
#elif STATUS_PROBE >= 9 && STATUS_PROBE <= 11
#include "routes.h"
#if STATUS_PROBE == 10 || STATUS_PROBE == 11
#include "wds.h"
#endif
#if STATUS_PROBE == 10
#include "profiles.h"
#elif STATUS_PROBE == 11
#include "roles.h"
#endif
#endif

typedef struct {
#if STATUS_PROBE == 40
    Registration ims;
#elif STATUS_PROBE >= 36
    LteTrial trial;
#if STATUS_PROBE == 39
    CallRecord last;
#endif
#elif STATUS_PROBE == 35
    CallWatch watch;
#elif STATUS_PROBE == 34
    Paired paired;
#elif STATUS_PROBE >= 32
    HostPath path;
#elif STATUS_PROBE == 31
    Paired paired;
#elif STATUS_PROBE == 30
    Secondary secondary;
#elif STATUS_PROBE == 29
    ProfileCheck check;
#elif STATUS_PROBE >= 24
    Session session;
#elif STATUS_PROBE == 23
    Active active;
#elif STATUS_PROBE >= 21
    Links links;
#elif STATUS_PROBE == 20
    Radio radio;
    Profiles profiles;
#elif STATUS_PROBE == 19
    Startup startup;
#elif STATUS_PROBE == 18
    Comparison comparison;
#elif STATUS_PROBE == 17
    Watch watch;
#elif STATUS_PROBE >= 13 && STATUS_PROBE <= 16
    Radio radio;
#elif STATUS_PROBE == 12
    Roles roles;
    Inventory inventory;
#elif STATUS_PROBE == 11
    Roles roles;
    NameCheck names;
#elif STATUS_PROBE == 10
    Profiles profiles;
    NameCheck names;
#elif STATUS_PROBE == 9
    Routes routes;
#elif STATUS_PROBE == 8
    Host host;
#elif STATUS_PROBE == 7
    Catalog catalog;
#else
    Summary summary;
    Previous previous;
#endif
    U32 loader_error, file_error, missing_export, saved, used_temp, exit_code;
    Wide folder[PATH_CAP];
    Wide filename[48];
} Run;
U32 run_probe(void *context);
void previous_report(Run *app);
#endif
