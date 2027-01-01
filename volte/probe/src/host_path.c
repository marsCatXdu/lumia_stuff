/* WP8.1 local interface selection test. WDS status/runtime GETs, the
 * IP Helper snapshots and disposable UDP sockets. Only the 0.32 regression
 * target includes the WwanProt adapter list query.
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
#if STATUS_PROBE == 32
    __typeof__(&ConvertInterfaceGuidToLuid) convert;
#endif
    U32 address;
} Scan;
#if STATUS_PROBE == 32
static union { U32 align; Byte raw[LIST_BYTES]; } reply;

#endif
static void wipe(void *p,U32 n) {
    for (U32 i=0;i<n;++i) ((volatile Byte *)p)[i]=0;
}
#if STATUS_PROBE == 32
static U32 failure(void) {
    U32 code=GetLastError();
    return code ? code : ERROR_GEN_FAILURE;
}
#endif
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

#if STATUS_PROBE == 32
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

#endif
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

#if STATUS_PROBE == 32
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
#else
/* IPv4 table membership is independent of the device directory. Match
 * the exact layer bearing P1, then the same layer on each idle pair.
 * An absent IPv4 row is useful evidence and does not hide socket results. */
_Static_assert(sizeof(MIB_IPINTERFACE_ROW)==168 &&
               offsetof(MIB_IPINTERFACE_TABLE,Table)==8 &&
               offsetof(MIB_IPINTERFACE_ROW,InterfaceLuid)==8 &&
               offsetof(MIB_IPINTERFACE_ROW,InterfaceIndex)==16 &&
               offsetof(MIB_IPINTERFACE_ROW,Connected)==156,"RM-892 IPv4 layout");
static U32 ipv4_rows(HMODULE lib,const Scan *x,HostPath *s) {
    __typeof__(&GetIpInterfaceTable) get=LOOKUP(lib,GetIpInterfaceTable);
    __typeof__(&FreeMibTable) drop=LOOKUP(lib,FreeMibTable);
    if (!get || !drop) return ERROR_PROC_NOT_FOUND;
    MIB_IPINTERFACE_TABLE *t=NULL;
    U32 rc=get(AF_INET,&t);
    if (rc) return rc;
    if (!t) return ERROR_INVALID_DATA;
    if (t->NumEntries>4096) rc=ERROR_INVALID_DATA;
    int higher=0;
    for (U32 i=0;i<STACKS;++i) if (x->pair[i].hi==x->primary) higher=1;
    U32 matched=0,live=0,primary_up=0,spare=0;
    for (U32 i=0;i<STACKS && !rc;++i) {
        const MIB_IF_ROW2 *r=higher ? x->pair[i].hi : x->pair[i].lo;
        int seen=0;
        for (U32 j=0;j<t->NumEntries;++j) {
            const MIB_IPINTERFACE_ROW *v=t->Table+j;
            int id=v->InterfaceIndex==r->InterfaceIndex;
            int luid=v->InterfaceLuid.Value==r->InterfaceLuid.Value;
            if (!id && !luid) continue;
            if (seen || !id || !luid || v->Family!=AF_INET || v->Connected>1) {
                rc=ERROR_INVALID_DATA;
                break;
            }
            seen=1;
            ++matched;
            if (r==x->spare) spare=1;
            if (v->Connected) {
                ++live;
                if (r==x->primary) primary_up=1;
            }
        }
    }
    drop(t);
    if (!rc) {
        s->matched=matched; s->live=live; s->spare_row=spare;
        s->exact=(matched==STACKS && live==1 && primary_up);
    }
    return rc;
}

/* Setter always uses network order. Preserve get/set errors separately
 * from readback size and byte order. Never log an index or an address. */
static void option(const Sockets *a,SOCKET h,const MIB_IF_ROW2 *r,int set,IfRead *o) {
    U32 host=r->InterfaceIndex,network=__builtin_bswap32(host),got=0;
    int n=sizeof(got);
    if (set && a->set(h,IPPROTO_IP,IP_UNICAST_IF,(const char *)&network,sizeof(network))) {
        o->kind=SET_ERROR; o->detail=net_error(a); return;
    }
    if (a->get(h,IPPROTO_IP,IP_UNICAST_IF,(char *)&got,&n)) {
        o->kind=GET_ERROR; o->detail=net_error(a); return;
    }
    if (n!=4) { o->kind=SHORT_VALUE; o->detail=(U32)n; return; }
    if (!got) o->kind=ZERO_INDEX;
    else if (host==got) o->kind=network==got ? BOTH_ORDERS : NATIVE_INDEX;
    else o->kind=network==got ? NETWORK_INDEX : OTHER_INDEX;
}
static U32 local_bind(const Sockets *a,SOCKET h,U32 ip) {
    SOCKADDR_IN local;
    wipe(&local,sizeof(local));
    local.sin_family=AF_INET;
    local.sin_addr.s_addr=ip;
    U32 rc=0;
    if (a->bind(h,(const SOCKADDR *)&local,sizeof(local))) rc=net_error(a);
    else if (ip) {
        /* getsockname can be indeterminate on an unconnected wildcard
         * socket. Only require an exact endpoint for the P1 control. */
        int len=sizeof(local);
        wipe(&local,sizeof(local));
        if (a->local(h,(SOCKADDR *)&local,&len)) rc=net_error(a);
        else if (len!=sizeof(local) || local.sin_family!=AF_INET ||
                 local.sin_addr.s_addr!=ip || !local.sin_port) rc=ERROR_INVALID_DATA;
    }
    wipe(&local,sizeof(local));
    return rc;
}
static void before_bind(const Sockets *a,const MIB_IF_ROW2 *r,U32 ip,BindTrial *t,HostPath *s) {
    SOCKET h=a->open(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if (h==INVALID_SOCKET) {
        t->before.kind=OPEN_ERROR; t->before.detail=net_error(a); return;
    }
    option(a,h,r,1,&t->before);
    t->bind=local_bind(a,h,ip);
    if (!t->bind && t->before.kind!=SET_ERROR) option(a,h,r,0,&t->after);
    if (a->close(h)) s->close=net_error(a);
}
static void after_bind(const Sockets *a,const Scan *x,HostPath *s) {
    SOCKET h=a->open(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if (h==INVALID_SOCKET) { s->first.kind=OPEN_ERROR; s->first.detail=net_error(a); return; }
    s->wild=local_bind(a,h,0);
    if (!s->wild) {
        option(a,h,x->primary,1,&s->first);
        if (x->spare) {
            option(a,h,x->spare,1,&s->second);
            option(a,h,x->primary,1,&s->back);
        }
    }
    if (a->close(h)) s->close=net_error(a);
}
static int recognized(const IfRead *o) {
    return o->kind==NATIVE_INDEX || o->kind==NETWORK_INDEX || o->kind==BOTH_ORDERS;
}
static int switches(const HostPath *s) {
    if (s->wild || !recognized(&s->first) || !recognized(&s->second) ||
        !recognized(&s->back) || s->first.kind!=s->back.kind) return 0;
    return s->first.kind==s->second.kind ||
           s->first.kind==BOTH_ORDERS || s->second.kind==BOTH_ORDERS;
}
#endif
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
#if STATUS_PROBE == 32
    check_socket(&a,x->primary,x->address,&s->primary_if,s);
    if (x->spare && !s->close) check_socket(&a,x->spare,0,&s->spare_if,s);
#else
    before_bind(&a,x->primary,x->address,&s->primary,s);
    if (x->spare && !s->close) before_bind(&a,x->spare,0,&s->idle_test,s);
    if (!s->close) after_bind(&a,x,s);
#endif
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
#if STATUS_PROBE == 32
    x->convert=LOOKUP(lib,ConvertInterfaceGuidToLuid);
#endif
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
#if STATUS_PROBE == 32
    s->list=directory(x,s,topology);
    if (!s->tables && !s->p1 && !s->close) {
        U32 rc=sockets(x,s);
        if (rc) s->primary_if=rc;
    }
#else
    if (!s->tables && !s->p1) {
        if (topology && x->spare) s->v4=ipv4_rows(lib,x,s);
        s->startup=sockets(x,s);
    }
#endif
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
#if STATUS_PROBE == 32
    s->tables=s->list=s->primary_if=s->bind=s->spare_if=s->p1=UNKNOWN;
#else
    wipe(s,sizeof(*s));
    s->tables=s->p1=s->v4=s->spare_row=s->startup=UNKNOWN;
    s->primary.bind=s->idle_test.bind=s->wild=UNKNOWN;
#endif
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
#if STATUS_PROBE == 32
    event(log,"wwan_list",(S32)s->list);
    event(log,"socket_primary",(S32)s->primary_if);
    event(log,"local_bind",(S32)s->bind);
    event(log,"socket_spare",(S32)s->spare_if);
    if (s->close || s->released!=s->opened) return 4;
    if (s->tables || s->p1) return 1;
    if (s->primary_if || s->bind || s->spare_if) return 2;
    return s->list || s->count!=STACKS || s->mapped!=STACKS || s->live!=1 ? 3 : 0;
#else
    event(log,"ipv4_table",(S32)s->v4);
    event(log,"primary_bind",(S32)s->primary.bind);
    event(log,"idle_bind",(S32)s->idle_test.bind);
    event(log,"bound_primary",(S32)s->first.kind);
    event(log,"bound_idle",(S32)s->second.kind);
    event(log,"bound_control",(S32)s->back.kind);
    if (s->close || s->released!=s->opened) return 4;
    if (s->tables || s->p1) return 1;
    if (s->startup || s->primary.bind || s->idle_test.bind ||
        !recognized(&s->primary.after) || !recognized(&s->idle_test.after) ||
        !switches(s)) return 2;
    return !s->exact ? 3 : 0;
#endif
}
