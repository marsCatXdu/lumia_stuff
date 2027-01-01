/* Use the bundled ARM Windows header layouts for the IP Helper tables.
 * Report only counts and local comparisons. No packet transmission. */
#define _WIN32_WINNT 0x0603
#include <winsock2.h>
#include <ws2ipdef.h>
#include <iphlpapi.h>
#include <netioapi.h>
#include <stddef.h>
#include "links.h"

_Static_assert(sizeof(MIB_IF_ROW2)==1352 && offsetof(MIB_IF_TABLE2,Table)==8 &&
    offsetof(MIB_IF_ROW2,Type)==1128 && offsetof(MIB_IF_ROW2,OperStatus)==1156,
    "WP8.1 interface layout");
_Static_assert(sizeof(MIB_IPFORWARD_ROW2)==104 && offsetof(MIB_IPFORWARD_TABLE2,Table)==8 &&
    offsetof(MIB_IPFORWARD_ROW2,DestinationPrefix)==12 &&
    offsetof(MIB_IPFORWARD_ROW2,DestinationPrefix.PrefixLength)==40,
    "WP8.1 route layout");

#if STATUS_PROBE == 22
_Static_assert(offsetof(MIB_IF_ROW2,InterfaceIndex)==8 &&
    offsetof(MIB_IF_ROW2,InterfaceAndOperStatusFlags)==1152 &&
    sizeof(MIB_IFSTACK_ROW)==8 && offsetof(MIB_IFSTACK_TABLE,Table)==4,
    "WP8.1 stack layout");

/* Return 0 for non-cellular, 1 for other cellular, 2 for cellular up. */
static U32 layer(const MIB_IF_TABLE2 *it,U32 index) {
    if (!index) return 0;
    for (U32 i=0;i<it->NumEntries;++i) {
        const MIB_IF_ROW2 *r=&it->Table[i];
        if (r->InterfaceIndex==index && (r->Type==243 || r->Type==244))
            return 1+(r->OperStatus==IfOperStatusUp);
    }
    return 0;
}

static void count_stack(HMODULE lib,__typeof__(&FreeMibTable) drop,
                        const MIB_IF_TABLE2 *it,WindowsLinks *w) {
    __typeof__(&GetIfStackTable) stack=(__typeof__(stack))GetProcAddress(lib,"GetIfStackTable");
    MIB_IFSTACK_TABLE *st=NULL;
    w->stack_error=stack ? stack(&st) : 127;
    if (w->stack_error) return;
    if (!st || st->NumEntries>4096) w->stack_error=13;
    else for (U32 i=0;i<st->NumEntries;++i) {
        const MIB_IFSTACK_ROW *r=&st->Table[i];
        if (r->HigherLayerInterfaceIndex==r->LowerLayerInterfaceIndex) continue;
        U32 hi=layer(it,r->HigherLayerInterfaceIndex);
        U32 lo=layer(it,r->LowerLayerInterfaceIndex);
        if (hi && lo) ++w->pairs;
        if (hi==2 && lo==2) ++w->both_up;
    }
    if (st) drop(st);
}
#endif

#if STATUS_PROBE >= 27
_Static_assert(sizeof(MIB_UNICASTIPADDRESS_ROW)==80 &&
    offsetof(MIB_UNICASTIPADDRESS_TABLE,Table)==8 &&
    offsetof(MIB_UNICASTIPADDRESS_ROW,InterfaceLuid)==32 &&
    offsetof(MIB_UNICASTIPADDRESS_ROW,InterfaceIndex)==40 &&
    offsetof(MIB_UNICASTIPADDRESS_ROW,ValidLifetime)==52 &&
    offsetof(MIB_UNICASTIPADDRESS_ROW,DadState)==64,
    "WP8.1 unicast layout");

/* Bit 0 for default cellular, bit 1 for other up cellular. A missing
 * table or WDS address is unknown, distinct from a verified zero hits. */
static void match_addresses(HMODULE lib,__typeof__(&FreeMibTable) drop,
                            const MIB_IF_TABLE2 *it,WindowsLinks *w) {
    __typeof__(&GetUnicastIpAddressTable) get=
        (__typeof__(get))GetProcAddress(lib,"GetUnicastIpAddressTable");
    MIB_UNICASTIPADDRESS_TABLE *ut=NULL;
    if (!get || get(AF_INET,&ut) || !ut) return;
    if (ut->NumEntries<=4096) {
        for (U32 k=0;k<2;++k) if (w->compare[k]) w->match[k]=0;
        for (U32 i=0;i<ut->NumEntries;++i) {
            const MIB_UNICASTIPADDRESS_ROW *a=&ut->Table[i];
            if (a->Address.si_family!=AF_INET || !a->ValidLifetime ||
                a->DadState!=IpDadStatePreferred) continue;
            /* WDS encodes an integer LE. SOCKADDR_IN holds network bytes. */
            U32 ip=__builtin_bswap32(a->Address.Ipv4.sin_addr.s_addr);
            if (!ip || (ip!=w->compare[0] && ip!=w->compare[1])) continue;
            for (U32 j=0;j<it->NumEntries;++j) {
                const MIB_IF_ROW2 *r=&it->Table[j];
                if ((r->Type!=243 && r->Type!=244) || r->OperStatus!=IfOperStatusUp ||
                    r->InterfaceIndex!=a->InterfaceIndex ||
                    r->InterfaceLuid.Value!=a->InterfaceLuid.Value) continue;
                U32 flag=r->InterfaceIndex==w->route_index &&
                    (U32)r->InterfaceLuid.Value==w->route_low &&
                    (U32)(r->InterfaceLuid.Value>>32)==w->route_high ? 1 : 2;
                for (U32 k=0;k<2;++k) if (ip==w->compare[k]) w->match[k]|=flag;
            }
        }
    }
    drop(ut);
}
#endif

static U32 snapshot(WindowsLinks *w) {
    WCHAR path[512];
    static const WCHAR tail[]=L"\\IPHLPAPI.DLL";
    U32 n=GetSystemDirectoryW(path,512);
    if (!n || n>512-sizeof(tail)/sizeof(WCHAR)) return 122;
    for (U32 j=0;j<sizeof(tail)/sizeof(WCHAR);++j) path[n+j]=tail[j];
    HMODULE lib=LoadLibraryExW(path,NULL,0);
    if (!lib) return 126;
    __typeof__(&GetIfTable2) interfaces=(__typeof__(interfaces))GetProcAddress(lib,"GetIfTable2");
    __typeof__(&GetIpForwardTable2) routes=(__typeof__(routes))GetProcAddress(lib,"GetIpForwardTable2");
    __typeof__(&FreeMibTable) drop=(__typeof__(drop))GetProcAddress(lib,"FreeMibTable");
    if (!interfaces || !drop) return 127;
    MIB_IF_TABLE2 *it=NULL;
    U32 rc=interfaces(&it);
    if (rc) return rc;
    if (!it) return 13;
    if (it->NumEntries>256) { drop(it); return 13; }
    MIB_IPFORWARD_TABLE2 *rt=NULL;
    w->route_error=routes ? routes(AF_UNSPEC,&rt) : 127;
    if (w->route_error) rt=NULL;
    else if (!rt || rt->NumEntries>4096) w->route_error=13;

    for (U32 i=0;i<it->NumEntries;++i) {
        const MIB_IF_ROW2 *r=&it->Table[i];
        /* WWANPP and WWANPP2. The factory INF sets type 244. */
        if (r->Type!=243 && r->Type!=244) continue;
        ++w->total;
#if STATUS_PROBE == 22
        w->hardware+=r->InterfaceAndOperStatusFlags.HardwareInterface;
        w->filter+=r->InterfaceAndOperStatusFlags.FilterInterface;
#endif
        if (r->OperStatus!=IfOperStatusUp) continue;
        ++w->up;
        if (w->route_error) continue;
        U32 has4=0,has6=0;
        for (U32 j=0;j<rt->NumEntries;++j) {
            const MIB_IPFORWARD_ROW2 *p=&rt->Table[j];
            if (p->InterfaceIndex!=r->InterfaceIndex ||
                p->InterfaceLuid.Value!=r->InterfaceLuid.Value ||
                p->DestinationPrefix.PrefixLength || p->Loopback || !p->ValidLifetime) continue;
            if (p->DestinationPrefix.Prefix.si_family==AF_INET) has4=1;
            if (p->DestinationPrefix.Prefix.si_family==AF_INET6) has6=1;
        }
#if STATUS_PROBE >= 24
        if (has4) {
            w->route_index=r->InterfaceIndex;
            w->route_low=(U32)r->InterfaceLuid.Value;
            w->route_high=(U32)(r->InterfaceLuid.Value>>32);
        }
#endif
        w->v4+=has4; w->v6+=has6;
    }
    if (rt) drop(rt);
#if STATUS_PROBE >= 27
    if (!w->route_error && w->v4==1 && (w->compare[0] || w->compare[1]))
        match_addresses(lib,drop,it,w);
#endif
#if STATUS_PROBE == 22
    count_stack(lib,drop,it,w);
#endif
    drop(it);
    return 0;
}

U32 read_windows_links(Log log,WindowsLinks *w) {
#if STATUS_PROBE >= 27
    w->match[0]=w->match[1]=UNKNOWN;
#endif
    w->if_error=snapshot(w);
#if STATUS_PROBE >= 27
    for (U32 k=0;k<2;++k) ((volatile U32 *)w->compare)[k]=0;
#endif
    event(log,"if_error",(S32)w->if_error);
    if (!w->if_error) {
        event(log,"wwan_total",(S32)w->total);
        event(log,"wwan_up",(S32)w->up);
#if STATUS_PROBE == 22
        event(log,"wwan_hw",(S32)w->hardware);
        event(log,"wwan_filter",(S32)w->filter);
        event(log,"stack_error",(S32)w->stack_error);
        if (!w->stack_error) {
            event(log,"wwan_pairs",(S32)w->pairs);
            event(log,"wwan_pairs_up",(S32)w->both_up);
        }
#endif
        event(log,"route_error",(S32)w->route_error);
        if (!w->route_error) {
            event(log,"wwan_default4",(S32)w->v4);
            event(log,"wwan_default6",(S32)w->v6);
        }
    }
#if STATUS_PROBE == 22
    if (w->stack_error) return 1;
#endif
    return w->if_error || w->route_error;
}

#if STATUS_PROBE == 34
/* Bind to the new address only after a distinct nondefault WWAN row
 * matched the temporary WDS profile. No peer, send or receive API. */
U32 bind_secondary(U32 ip) {
    static const WCHAR tail[]=L"\\WS2_32.DLL";
    WCHAR path[512];
    U32 n=GetSystemDirectoryW(path,512);
    if (!ip || !n || n>512-sizeof(tail)/sizeof(*tail)) return 13;
    for (U32 i=0;i<sizeof(tail)/sizeof(*tail);++i) path[n+i]=tail[i];
    HMODULE lib=LoadLibraryExW(path,NULL,0);
    if (!lib) return 126;
#define SOCKET_FN(var,sym) __typeof__(&sym) var=(__typeof__(&sym))GetProcAddress(lib,#sym); if (!var) return 127
    SOCKET_FN(start,WSAStartup);
    SOCKET_FN(finish,WSACleanup);
    SOCKET_FN(open_socket,socket);
    SOCKET_FN(local_bind,bind);
    SOCKET_FN(local,getsockname);
    SOCKET_FN(close_socket,closesocket);
    SOCKET_FN(error,WSAGetLastError);
#undef SOCKET_FN
    WSADATA d;
    U32 rc=start(0x202,&d);
    if (rc) return rc;
    SOCKET h=open_socket(AF_INET,SOCK_DGRAM,IPPROTO_UDP);
    if (h==INVALID_SOCKET) rc=error() ?: 31;
    else {
        SOCKADDR_IN addr;
        for (U32 i=0;i<sizeof(addr);++i) ((volatile Byte *)&addr)[i]=0;
        addr.sin_family=AF_INET;
        addr.sin_addr.s_addr=__builtin_bswap32(ip);
        if (local_bind(h,(const SOCKADDR *)&addr,sizeof(addr))) rc=error() ?: 31;
        else {
            int len=sizeof(addr);
            addr.sin_addr.s_addr=0;
            if (local(h,(SOCKADDR *)&addr,&len)) rc=error() ?: 31;
            else if (len!=sizeof(addr) || addr.sin_family!=AF_INET || !addr.sin_port ||
                     addr.sin_addr.s_addr!=__builtin_bswap32(ip)) rc=13;
        }
        for (U32 i=0;i<sizeof(addr);++i) ((volatile Byte *)&addr)[i]=0;
        if (close_socket(h)) rc=error() ?: 31;
    }
    if (finish()) rc=error() ?: 31;
    return rc;
}
#endif
