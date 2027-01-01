/* WP8.1 local interface selection test. WDS status/runtime GETs, the
 * WwanProt adapter list, IP Helper snapshots and disposable UDP sockets.
 * No connection, network packet, route edit, OID set or profile command. */
#define _WIN32_WINNT 0x0603
#include <winsock2.h>
#include <ws2ipdef.h>
#include <iphlpapi.h>
#include <netioapi.h>
#include <stddef.h>
#include "host_path.h"

_Static_assert(sizeof(MIB_IF_ROW2)==1352 && offsetof(MIB_IF_ROW2,InterfaceGuid)==12 &&
               offsetof(MIB_IF_ROW2,Type)==1128 && offsetof(MIB_IF_ROW2,OperStatus)==1156 &&
               sizeof(MIB_IFSTACK_ROW)==8 && sizeof(MIB_IPFORWARD_ROW2)==104 &&
               sizeof(MIB_UNICASTIPADDRESS_ROW)==80 && sizeof(SOCKADDR_IN)==16,
               "WP8.1 ARM network layout");

enum { STACKS=4, LIMIT=16, LIST_BYTES=16384, DEVICE_LIST=0x12c800 };
typedef struct {
    const MIB_IF_ROW2 *hi,*lo;
    U32 has_device;
} Pair;
typedef struct {
    MIB_IF_TABLE2 *it;
    MIB_IFSTACK_TABLE *st;
    MIB_IPFORWARD_TABLE2 *rt;
    MIB_UNICASTIPADDRESS_TABLE *ut;
    const MIB_IF_ROW2 *primary,*spare;
    Pair pair[STACKS];
    __typeof__(&ConvertInterfaceGuidToLuid) convert;
    U32 address;
} Scan;
static union { U32 align; Byte raw[LIST_BYTES]; } reply;

static void wipe(void *p,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}
static U32 failure(void) {
    U32 code=GetLastError();
    return code ? code : ERROR_GEN_FAILURE;
}
static HMODULE library(const WCHAR *file) {
    WCHAR path[512];
    U32 n=GetSystemDirectoryW(path,512);
    if (!n || n>=512) return NULL;
    do {
        if (n>=512) return NULL;
        path[n++]=*file;
    } while (*file++);
    return LoadLibraryExW(path,NULL,0);
}
#define LOOKUP(lib,name) ((__typeof__(&name))GetProcAddress(lib,#name))
static int cell(const MIB_IF_ROW2 *r) { return r->Type==243 || r->Type==244; }
static int down(const MIB_IF_ROW2 *r) {
    return r->OperStatus==IfOperStatusDown || r->OperStatus==IfOperStatusLowerLayerDown;
}
static const MIB_IF_ROW2 *find_row(const Scan *x,U32 index) {
    if (!index) return NULL;
    for (U32 i=0;i<x->it->NumEntries;++i) {
        const MIB_IF_ROW2 *r=x->it->Table+i;
        if (r->InterfaceIndex==index && cell(r)) return r;
    }
    return NULL;
}
static int defaults(const Scan *x,const MIB_IF_ROW2 *r) {
    for (U32 i=0;i<x->rt->NumEntries;++i) {
        const MIB_IPFORWARD_ROW2 *p=x->rt->Table+i;
        if (p->InterfaceIndex==r->InterfaceIndex &&
            p->InterfaceLuid.Value==r->InterfaceLuid.Value &&
            p->DestinationPrefix.Prefix.si_family==AF_INET &&
            p->DestinationPrefix.PrefixLength==0 && !p->Loopback && p->ValidLifetime) return 1;
    }
    return 0;
}

/* Require a unique cellular default and the very same interface, LUID
 * and usable address in the unicast table. Never infer a QMUX number from
 * NDIS enumeration order. Retain only the ordinary P1 address in memory. */
static U32 primary(Scan *x) {
    U32 n=0;
    for (U32 i=0;i<x->it->NumEntries;++i) {
        const MIB_IF_ROW2 *r=x->it->Table+i;
        if (!cell(r)) continue;
        if (!r->InterfaceIndex || !r->InterfaceLuid.Value) return ERROR_INVALID_DATA;
        for (U32 j=0;j<i;++j) {
            const MIB_IF_ROW2 *prev=x->it->Table+j;
            if (r->InterfaceIndex==prev->InterfaceIndex ||
                r->InterfaceLuid.Value==prev->InterfaceLuid.Value) return ERROR_INVALID_DATA;
        }
        if (r->OperStatus==IfOperStatusUp && defaults(x,r)) { x->primary=r; ++n; }
    }
    if (n!=1 || !x->address) return ERROR_NOT_FOUND;
    n=0;
    for (U32 i=0;i<x->ut->NumEntries;++i) {
        const MIB_UNICASTIPADDRESS_ROW *a=x->ut->Table+i;
        if (a->Address.si_family!=AF_INET || !a->ValidLifetime ||
            a->DadState!=IpDadStatePreferred ||
            a->Address.Ipv4.sin_addr.s_addr!=x->address) continue;
        if (a->InterfaceIndex!=x->primary->InterfaceIndex ||
            a->InterfaceLuid.Value!=x->primary->InterfaceLuid.Value) return ERROR_INVALID_DATA;
        ++n;
    }
    return n==1 ? 0 : ERROR_NOT_FOUND;
}

static int contains(const Pair *p,const MIB_IF_ROW2 *r) { return r==p->hi || r==p->lo; }
static int pairs(Scan *x,HostPath *s) {
    U32 cells=0;
    for (U32 j=0;j<x->it->NumEntries;++j) cells+=cell(x->it->Table+j);
    Pair *current=NULL,*other=NULL;
    for (U32 i=0;i<x->st->NumEntries;++i) {
        const MIB_IFSTACK_ROW *r=x->st->Table+i;
        const MIB_IF_ROW2 *hi=find_row(x,r->HigherLayerInterfaceIndex);
        const MIB_IF_ROW2 *lo=find_row(x,r->LowerLayerInterfaceIndex);
        if (!hi || !lo || hi==lo) continue;
        if (s->pairs>=STACKS) return 0;
        for (U32 j=0;j<s->pairs;++j)
            if (contains(x->pair+j,hi) || contains(x->pair+j,lo)) return 0;
        Pair *p=x->pair+s->pairs++;
        p->hi=hi; p->lo=lo;
        if (!s->p1 && contains(p,x->primary) &&
            hi->OperStatus==IfOperStatusUp && lo->OperStatus==IfOperStatusUp) current=p;
        else if (down(hi) && down(lo) && !defaults(x,hi) && !defaults(x,lo)) {
            ++s->idle;
            if (!other) other=p;
        }
    }
    if (cells!=2*STACKS || s->pairs!=STACKS) return 0;
    /* Only use the corresponding layer of a separate down stack. This
     * socket has no address, peer or traffic. It cannot confirm readiness. */
    if (current && other && s->idle==STACKS-1)
        x->spare=current->hi==x->primary ? other->hi : other->lo;
    return 1;
}

static U32 le(const Byte *p) {
    return p[0] | (U32)p[1]<<8 | (U32)p[2]<<16 | (U32)p[3]<<24;
}
static int hex(WCHAR ch) {
    if (ch>='0' && ch<='9') return ch-'0';
    ch|=32;
    return ch>='a' && ch<='f' ? ch-'a'+10 : -1;
}
static int device(const WCHAR *p,U32 chars,GUID *guid) {
    static const WCHAR prefix[]=L"\\device\\";
    if ((chars!=45 && chars!=47) || p[chars-1]) return 0;
    for (U32 i=0;i<8;++i) {
        WCHAR ch=p[i];
        if (ch>='A' && ch<='Z') ch+=32;
        if (ch!=prefix[i]) return 0;
    }
    p+=8;
    if (chars==47) {
        if (p[0]!='{' || p[37]!='}') return 0;
        ++p;
    }
    static const Byte order[]={3,2,1,0,5,4,7,6,8,9,10,11,12,13,14,15};
    U32 any=0;
    for (U32 i=0;i<16;++i) {
        if ((i==4 || i==6 || i==8 || i==10) && *p++!='-') return 0;
        int a=hex(*p++),b=hex(*p++);
        if (a<0 || b<0) return 0;
        ((Byte *)guid)[order[i]]=(Byte)(a*16+b);
        any|=a|b;
    }
    return any!=0;
}

static int same_guid(const GUID *a,const GUID *b) {
    for (U32 i=0;i<sizeof(GUID);++i)
        if (((const Byte *)a)[i]!=((const Byte *)b)[i]) return 0;
    return 1;
}

/* The pinned NDISUIO driver writes a count, offsets, byte lengths and
 * terminated names. Validate the complete layout before resolving GUIDs. */
static U32 match_list(Scan *x,HostPath *s,U32 size,int topology) {
    if (size<4 || size>LIST_BYTES) return ERROR_INVALID_DATA;
    const Byte *b=reply.raw;
    U32 n=le(b);
    if (n>LIMIT || size<4+8*n) return ERROR_INVALID_DATA;
    GUID keys[LIMIT];
    U32 at=4+8*n;
    for (U32 i=0;i<n;++i) {
        U32 off=le(b+4+4*i),len=le(b+4+4*(i+n));
        if (off!=at || len>size-at || (len&1) ||
            !device((const WCHAR *)(b+at),len/2,keys+i)) return ERROR_INVALID_DATA;
        for (U32 j=0;j<i;++j)
            if (same_guid(keys+i,keys+j)) return ERROR_INVALID_DATA;
        at+=len;
    }
    if (at!=size) return ERROR_INVALID_DATA;
    s->count=n;
    if (!topology) return 0;
    if (!x->convert) return ERROR_PROC_NOT_FOUND;
    for (U32 i=0;i<n;++i) {
        NET_LUID luid;
        U32 rc=x->convert(keys+i,&luid);
        if (rc) return rc;
        for (U32 j=0;j<STACKS;++j) {
            Pair *p=x->pair+j;
            const MIB_IF_ROW2 *r=p->hi->InterfaceLuid.Value==luid.Value ? p->hi :
                                 p->lo->InterfaceLuid.Value==luid.Value ? p->lo : NULL;
            if (!r) continue;
            if (p->has_device || !same_guid(&r->InterfaceGuid,keys+i))
                return ERROR_INVALID_DATA;
            p->has_device=1; ++s->mapped;
            if (!s->p1 && contains(p,x->primary)) ++s->live;
        }
    }
    return 0;
}

static U32 directory(Scan *x,HostPath *s,int topology) {
    /* The GET list control code requires both access bits. Open shared,
     * issue that single no-input query, close immediately. Do not register
     * for indications or acquire a device/power reference. */
    HANDLE h=CreateFileW(L"\\\\.\\WwanProt",GENERIC_READ|GENERIC_WRITE,
                         FILE_SHARE_READ|FILE_SHARE_WRITE,NULL,OPEN_EXISTING,
                         FILE_ATTRIBUTE_NORMAL,NULL);
    if (h==INVALID_HANDLE_VALUE) return failure();
    DWORD n=0;
    BOOL ok=DeviceIoControl(h,DEVICE_LIST,NULL,0,reply.raw,LIST_BYTES,&n,NULL);
    U32 rc=ok ? 0 : failure();
    if (!CloseHandle(h)) s->close=failure();
    if (ok) rc=match_list(x,s,n,topology);
    wipe(&reply,sizeof(reply));
    return rc;
}

typedef struct {
    __typeof__(&WSAGetLastError) error;
    __typeof__(&socket) open;
    __typeof__(&closesocket) close;
    __typeof__(&setsockopt) set;
    __typeof__(&getsockopt) get;
    __typeof__(&bind) bind;
    __typeof__(&getsockname) local;
} Sockets;
static U32 net_error(const Sockets *a) {
    int rc=a->error();
    return rc ? (U32)rc : ERROR_GEN_FAILURE;
}

static void check_socket(const Sockets *a,const MIB_IF_ROW2 *row,U32 ip,
                         U32 *option,HostPath *s) {
    SOCKET h=a->open(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if (h==INVALID_SOCKET) { *option=net_error(a); return; }
    U32 index=__builtin_bswap32(row->InterfaceIndex),readback=0;
    int len=sizeof(readback);
    if (a->set(h,IPPROTO_IP,IP_UNICAST_IF,(const char *)&index,sizeof(index)) ||
        a->get(h,IPPROTO_IP,IP_UNICAST_IF,(char *)&readback,&len)) *option=net_error(a);
    else *option=len==4 && readback==index ? 0 : ERROR_INVALID_DATA;
    if (ip) {
        SOCKADDR_IN local;
        wipe(&local,sizeof(local));
        local.sin_family=AF_INET;
        local.sin_addr.s_addr=ip;
        len=sizeof(local);
        if (a->bind(h,(const SOCKADDR *)&local,sizeof(local))) s->bind=net_error(a);
        else {
            wipe(&local,sizeof(local));
            if (a->local(h,(SOCKADDR *)&local,&len)) s->bind=net_error(a);
            else s->bind=len==sizeof(local) && local.sin_family==AF_INET &&
                local.sin_addr.s_addr==ip && local.sin_port ? 0 : ERROR_INVALID_DATA;
        }
        wipe(&local,sizeof(local));
    }
    if (a->close(h)) s->close=net_error(a);
}
static U32 sockets(Scan *x,HostPath *s) {
    HMODULE lib=library(L"\\WS2_32.DLL");
    if (!lib) return ERROR_MOD_NOT_FOUND;
    __typeof__(&WSAStartup) start=LOOKUP(lib,WSAStartup);
    __typeof__(&WSACleanup) finish=LOOKUP(lib,WSACleanup);
    Sockets a={LOOKUP(lib,WSAGetLastError),LOOKUP(lib,socket),LOOKUP(lib,closesocket),
               LOOKUP(lib,setsockopt),LOOKUP(lib,getsockopt),LOOKUP(lib,bind),
               LOOKUP(lib,getsockname)};
    if (!start || !finish || !a.error || !a.open || !a.close || !a.set || !a.get ||
        !a.bind || !a.local) return ERROR_PROC_NOT_FOUND;
    WSADATA info;
    int rc=start(0x202,&info);
    if (rc) return (U32)rc;
    check_socket(&a,x->primary,x->address,&s->primary_if,s);
    if (x->spare && !s->close) check_socket(&a,x->spare,0,&s->spare_if,s);
    if (finish()) s->close=net_error(&a);
    return 0;
}
static void snapshot(Scan *x,HostPath *s) {
    HMODULE lib=library(L"\\IPHLPAPI.DLL");
    s->tables=ERROR_MOD_NOT_FOUND;
    if (!lib) return;
    __typeof__(&GetIfTable2) interfaces=LOOKUP(lib,GetIfTable2);
    __typeof__(&GetIfStackTable) stack=LOOKUP(lib,GetIfStackTable);
    __typeof__(&GetIpForwardTable2) routes=LOOKUP(lib,GetIpForwardTable2);
    __typeof__(&GetUnicastIpAddressTable) addresses=LOOKUP(lib,GetUnicastIpAddressTable);
    __typeof__(&FreeMibTable) drop=LOOKUP(lib,FreeMibTable);
    x->convert=LOOKUP(lib,ConvertInterfaceGuidToLuid);
    s->tables=ERROR_PROC_NOT_FOUND;
    if (!interfaces || !stack || !routes || !addresses || !drop) return;
    s->tables=interfaces(&x->it);
    if (s->tables) return;
    s->tables=stack(&x->st);
    if (!s->tables) s->tables=routes(AF_UNSPEC,&x->rt);
    if (!s->tables) s->tables=addresses(AF_INET,&x->ut);
    int topology=0;
    if (!s->tables) {
        if (!x->it || x->it->NumEntries>256 || !x->st || x->st->NumEntries>4096 ||
            !x->rt || x->rt->NumEntries>4096 || !x->ut || x->ut->NumEntries>4096)
            s->tables=ERROR_INVALID_DATA;
        else {
            s->p1=primary(x);
            topology=pairs(x,s);
        }
    }
    s->list=directory(x,s,topology);
    if (!s->tables && !s->p1 && !s->close) {
        U32 rc=sockets(x,s);
        if (rc) s->primary_if=rc;
    }
    if (x->ut) drop(x->ut);
    if (x->rt) drop(x->rt);
    if (x->st) drop(x->st);
    if (x->it) drop(x->it);
}

U32 check_path(const Client *api,Log log,HostPath *s) {
    Links links;
    Scan x;
    wipe(&links,sizeof(links));
    wipe(&x,sizeof(x));
    s->tables=s->list=s->primary_if=s->bind=s->spare_if=s->p1=UNKNOWN;
    int rc=read_links(api,log,&links);
    s->opened=links.opened;
    s->released=links.opened-(links.release_fail!=0);
    const Link *p=links.channel+3;
    s->runtime=p->result[1];
    if (!rc && !links.release_fail && links.opened==4 && links.matched==4 &&
        p->result[1].state==ACCEPTED && p->link==2 && p->profile==1 && p->family==4 &&
        links.channel[0].link==1 && links.channel[1].link==1 && links.channel[2].link==1)
        x.address=__builtin_bswap32(p->local4);
    wipe(&links,sizeof(links));
    snapshot(&x,s);
    wipe(&x,sizeof(x));
    event(log,"windows_tables",(S32)s->tables);
    event(log,"wwan_list",(S32)s->list);
    event(log,"socket_primary",(S32)s->primary_if);
    event(log,"local_bind",(S32)s->bind);
    event(log,"socket_spare",(S32)s->spare_if);
    if (s->close || s->released!=s->opened) return 4;
    if (s->tables || s->p1) return 1;
    if (s->primary_if || s->bind || s->spare_if) return 2;
    return s->list || s->count!=STACKS || s->mapped!=STACKS || s->live!=1 ? 3 : 0;
}
