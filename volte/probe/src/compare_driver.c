/* Compare regular files in the system directory with the exact factory
 * inputs used in the ARM tests. Do not load the driver or negotiate a
 * version. Only a match flag or an error leaves this module. */
#include "platform.h"

WIN U32 ReadFile(Handle,void *,U32,U32 *,void *);
typedef struct {
    U32 (*open)(Handle *,const Wide *,const Wide *,U32);
    U32 (*create)(Handle,Handle *,Byte *,U32,Byte *,U32,U32);
    U32 (*update)(Handle,Byte *,U32,U32);
    U32 (*finish)(Handle,Byte *,U32,U32);
    U32 (*destroy)(Handle);
    U32 (*close)(Handle,U32);
} HashApi;
#if STATUS_PROBE == 20
enum { COUNT=1, LIMIT=4*1024*1024 };
static const Wide names[COUNT][24]={L"\\DRIVERS\\qcmbb8960.sys"};
static const Byte expected[COUNT][32]={
#include "../build/mbb_hash.inc"
};
#elif STATUS_PROBE == 16
enum { COUNT=1, LIMIT=40*1024*1024 };
static const Wide names[COUNT][24]={L"\\qcdsp28960.mbn"};
static const Byte expected[COUNT][32]={
#include "../build/modem_hash.inc"
};
#else
enum { COUNT=3, LIMIT=4*1024*1024 };
static const Wide names[COUNT][24]={L"\\WMRil.dll",L"\\qccium8960.dll",L"\\rilProxy.dll"};
static const Byte expected[COUNT][32]={
#include "../build/driver_hashes.inc"
};
#endif
static Byte block[16384];

static U32 compare(const HashApi *api,Handle alg,Wide *path,U32 index,U32 *match) {
    Handle f=CreateFileW(path,0x80000000u,7,0,3,0x80,0);
    if (f==BAD) {
        U32 err=GetLastError();
        return err ? err : 1;
    }
    Handle hash=0;
    U32 rc=api->create(alg,&hash,0,0,0,0,0);
    if (!rc) {
        Byte digest[32];
        U32 total=0;
        for (;;) {
            U32 n=0;
            if (!ReadFile(f,block,sizeof(block),&n,0)) {
                rc=GetLastError();
                if (!rc) rc=1;
                break;
            }
            if (!n) break;
            if (n>sizeof(block) || total+n>LIMIT) { rc=223; break; }
            total+=n;
            rc=api->update(hash,block,n,0);
            if (rc) break;
        }
        if (!rc && !total) rc=38;
        if (!rc) rc=api->finish(hash,digest,sizeof(digest),0);
        U32 dropped=api->destroy(hash);
        if (!rc) rc=dropped;
        if (!rc) {
            U32 same=1;
            for (U32 k=0;k<sizeof(digest);++k) if (digest[k]!=expected[index][k]) same=0;
            *match=same;
        }
    }
    if (!CloseHandle(f) && !rc) rc=6;
    return rc;
}
static U32 scan(Radio *r) {
    static const Wide provider[24]=L"\\bcrypt.dll";
    Wide path[PATH_CAP];
    U32 n=GetSystemDirectoryW(path,PATH_CAP);
    if (!n || n>PATH_CAP-24) return 122;
    for (U32 j=0;j<24;++j) path[n+j]=provider[j];
    Handle dll=LoadLibraryExW(path,0,0);
    if (!dll) {
        U32 err=GetLastError();
        return err ? err : 126;
    }
    HashApi a;
#define GET(k,s) do { a.k=(__typeof__(a.k))GetProcAddress(dll,#s); if (!a.k) return 127; } while (0)
    GET(open,BCryptOpenAlgorithmProvider);
    GET(create,BCryptCreateHash);
    GET(update,BCryptHashData);
    GET(finish,BCryptFinishHash);
    GET(destroy,BCryptDestroyHash);
    GET(close,BCryptCloseAlgorithmProvider);
#undef GET
    Handle alg=0;
    U32 rc=a.open(&alg,L"SHA256",0,0);
    if (rc) return rc;
    for (U32 i=0;i<COUNT;++i) {
        for (U32 j=0;j<24;++j) path[n+j]=names[i][j];
        r->file_errors[i]=compare(&a,alg,path,i,&r->files[i]);
    }
    return a.close(alg,0);
}

U32 compare_driver(Log log,Radio *r) {
    for (U32 i=0;i<COUNT;++i) r->files[i]=UNKNOWN;
    U32 err=scan(r),failed=0;
    for (U32 i=0;i<COUNT;++i) {
        if (err && !r->file_errors[i]) r->file_errors[i]=err;
        if (r->file_errors[i]) { failed=1; r->files[i]=UNKNOWN; }
        event(log,"file_index",(S32)i);
        event(log,"match",(S32)r->files[i]);
        event(log,"file_status",(S32)r->file_errors[i]);
    }
    return failed;
}
