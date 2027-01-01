/* Passive observation of a call placed separately in the system Phone app.
 * One VOICE client. The sole request is an empty Get All Call Info.
 * No dial, end, indication registration, IMS, data or profile operation. */
#include "call_reader.h"

U32 watch_call(const Client *api,Log log,CallWatch *w) {
    w->reason=w->best_type=w->best_state=w->best_mode=w->release=UNKNOWN;
    void *h=open_voice(api);
    if (!h) return 1;
    WRITE(capture.client,h);
    U32 began=GetTickCount(),last=began,drain=0,failures=0;
    for (U32 i=0;i<=DURATION/INTERVAL;++i) {
        U32 now=GetTickCount();
        if (now-last>w->gap) w->gap=now-last;
        last=now;
        if (now-began>=DURATION) break;
        Byte empty=0;
        Outcome o={0};
        o.code=api->request(h,0x2f,&empty,0,reply,MAX_REPLY,&o.bytes,1000);
        ++w->polls;
        if (o.code) o.state=TRANSPORT;
        else if (decode(reply,o.bytes,0,&o)) ++w->lists;
        else if (o.state==ACCEPTED) ++w->missing;
        U32 used=o.code || o.bytes>MAX_REPLY ? MAX_REPLY : o.bytes;
        for (U32 k=0;k<used;++k) ((volatile Byte *)reply)[k]=0;
        if (!i) w->first=o;
        if (o.state!=ACCEPTED) { ++w->bad; ++failures; }
        else failures=0;
        if (failures>=3 || (!i && failures)) break;
        if (!i) WRITE(w->ready,1);
        if (READ(capture.end_seen) && ++drain>=3) break;
        if (READ(w->finish) || GetTickCount()-began>=DURATION) break;
        Sleep(INTERVAL);
    }
    WRITE(capture.client,0);
    w->release=(U32)api->release(h);
    w->elapsed=GetTickCount()-began;
    summarize(w);
    event(log,"lists",(S32)w->lists);
    event(log,"events",(S32)w->events);
    event(log,"max_gap_ms",(S32)w->gap);
    event(log,"release",(S32)w->release);
    if (w->release) return 4;
    if (w->mixed || w->other) return 5;
    if (!w->lists && !w->events) return 1;
    if (w->connected) return 0;
    return w->seen ? 3 : 2;
}
