/* Use the bundled ARM Windows header layouts for the IP Helper tables.
 * Only totals leave this function. No interface names, addresses or traffic. */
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
        w->v4+=has4; w->v6+=has6;
    }
    if (rt) drop(rt);
    drop(it);
    return 0;
}

U32 read_windows_links(Log log,WindowsLinks *w) {
    w->if_error=snapshot(w);
    event(log,"if_error",(S32)w->if_error);
    if (!w->if_error) {
        event(log,"wwan_total",(S32)w->total);
        event(log,"wwan_up",(S32)w->up);
        event(log,"route_error",(S32)w->route_error);
        if (!w->route_error) {
            event(log,"wwan_default4",(S32)w->v4);
            event(log,"wwan_default6",(S32)w->v6);
        }
    }
    return w->if_error || w->route_error;
}
