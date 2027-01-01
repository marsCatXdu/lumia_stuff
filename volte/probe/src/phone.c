/* Windows Phone 8.1 WinRT host. C ABI slots and IIDs are taken from the
 * RM-892 8.10.12393 Windows.winmd. Only the worker accesses radio drivers. */
#include "platform.h"
typedef struct { U32 a; U16 b,c; Byte d[8]; } Guid;
typedef struct Obj { void **vt; const Guid *iid; } Obj;
typedef S32 HR;
#define FAIL(x) ((x)<0)
#define CALL(o,i,...) ((HR(*)(Obj *, ...))((o)->vt[i]))((o), ##__VA_ARGS__)
#define DROP(o) do { if (o) CALL(o,2); } while (0)
WIN HR RoInitialize(U32);
WIN void RoUninitialize(void);
WIN HR RoGetActivationFactory(Handle, const Guid *, Obj **);
WIN HR WindowsCreateString(const Wide *, U32, Handle *);
WIN HR WindowsDeleteString(Handle);
WIN const Wide *WindowsGetStringRawBuffer(Handle, U32 *);

static const Guid source_iid={0xcd770614,0x65c4,0x426c,{0x94,0x94,0x34,0xfc,0x43,0x55,0x48,0x62}};
static const Guid view_iid={0xfaab5cd0,0x8924,0x45ac,{0xad,0x0f,0xa0,0x8f,0xae,0x5d,0x03,0x24}};
static const Guid core_iid={0x0aacf7a4,0x5e1d,0x49df,{0x80,0x34,0xfb,0x6a,0x68,0xbc,0x5e,0xd1}};
static const Guid data_iid={0x5612147b,0xe843,0x45e3,{0x94,0xd8,0x06,0x16,0x9e,0x3c,0x8e,0x17}};
static const Guid item_iid={0x4207a996,0xca2f,0x42f7,{0xbd,0xe8,0x8b,0x10,0x45,0x7a,0x7f,0x30}};
static const Guid dialog_iid={0x2d161777,0xa66f,0x4ea5,{0xbb,0x87,0x79,0x3f,0xfa,0x49,0x41,0xf2}};
static const Guid info_iid={0x36,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid unknown_iid={0,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid inspect_iid={0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
static const Guid agile_iid={0x94ea2b94,0xe9cc,0x49e0,{0xc0,0xff,0xee,0x64,0xca,0x8f,0x5b,0x90}};

static Obj *window;
static Run app;
static Wide message[640];
static U32 used;

static HR string(const Wide *s, Handle *out) {
    U32 n=0;
    while (s[n]) ++n;
    return WindowsCreateString(s,n,out);
}

static HR factory(const Wide *name, const Guid *iid, Obj **object) {
    Handle type=0;
    HR rc=string(name,&type);
    if (!FAIL(rc)) rc=RoGetActivationFactory(type,iid,object);
    WindowsDeleteString(type);
    return rc;
}

static void local_folder(void) {
    Obj *statics=0,*current=0,*folder=0,*item=0;
    Handle path=0;
    if (!FAIL(factory(L"Windows.Storage.ApplicationData",&data_iid,&statics)) &&
        !FAIL(CALL(statics,6,&current)) && !FAIL(CALL(current,12,&folder)) &&
        !FAIL(CALL(folder,0,&item_iid,&item)) && !FAIL(CALL(item,12,&path))) {
        U32 length=0;
        const Wide *p=WindowsGetStringRawBuffer(path,&length);
        if (p && length<PATH_CAP) {
            for (U32 i=0;i<length;++i) app.folder[i]=p[i];
            app.folder[length]=0;
        }
    }
    WindowsDeleteString(path);
    DROP(item); DROP(folder); DROP(current); DROP(statics);
}

static void add(const Wide *s) {
    while (*s && used<639) message[used++]=*s++;
    message[used]=0;
}
static void number(U32 n) {
    if (n==UNKNOWN) { add(L"?"); return; }
    Wide v[2]={0,0};
    U32 q=(U32)(((unsigned long long)n*0xcccccccdu)>>35);
    if (q) number(q);
    v[0]=(Wide)('0'+n-10*q);
    add(v);
}
#if STATUS_PROBE < 7 || (STATUS_PROBE >= 10 && STATUS_PROBE <= 16) || STATUS_PROBE == 18 || STATUS_PROBE == 19 || STATUS_PROBE == 20 || STATUS_PROBE >= 21
static void error_code(S32 rc) {
    if (rc < 0) { add(L"-"); number(0u - (U32)rc); }
    else number((U32)rc);
}
static void outcomes(const Outcome *pair, U32 count) {
    for (U32 j=0; j<count; ++j) {
        if (j) add(L"/");
        switch (pair[j].state) {
        case SKIPPED: add(L"-"); break;
        case TRANSPORT: add(L"T"); error_code(pair[j].code); break;
        case MALFORMED: add(L"bad"); break;
        case REJECTED: add(L"Q"); error_code(pair[j].code); break;
        case ACCEPTED: add(L"OK"); break;
        }
    }
}

#endif
#if STATUS_PROBE >= 8 && STATUS_PROBE <= 12
static void status_code(const Wide *kind, U32 code) {
    if (!code) add(L"OK");
    else {
        add(kind);
        if (code & 0x80000000u) { add(L"-"); number(0u-code); }
        else number(code);
    }
}
#endif
#if STATUS_PROBE == 9 || STATUS_PROBE == 10 || STATUS_PROBE == 11
static void show_record(const Selection *r) {
    if (r->tag) { status_code(r->tag,r->error); return; }
    if (!r->group) { add(L"-"); return; }
    Wide label[2]={r->kind,0};
    add(label); number(r->group);
    if (r->basic) add(L"*");
}
#endif
#if STATUS_PROBE >= 10 && STATUS_PROBE <= 12
static void show_result(const Outcome *o) {
    outcomes(o,1);
    if (o->has_detail) { add(L" X"); number(o->detail); }
}
#endif
#if STATUS_PROBE >= 40
#include "ims_ui.h"
#elif STATUS_PROBE >= 36
static void format_status(void) {
    const LteTrial *t=&app.trial;
    const CallWatch *s=&t->watch;
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"No call. QMI error "); number(app.loader_error); return;
    }
    if (t->check) add(L"CHECK CALL");
    else if (!t->requested) add(L"No call");
    else if (t->dial.state==REJECTED) add(L"Dial rejected");
    else if (s->connected) add(L"IP voice on LTE");
    else add(L"No LTE talk seen");
    add(L"  Exit "); number(app.exit_code);
    add(L"\nGate "); add(t->gate ? t->gate : L"-");
    add(L"  NAS "); outcomes(&t->home,1);
#if STATUS_PROBE >= 38
    add(L"  R"); number(t->roaming);
#endif
    add(L"\nList "); outcomes(&t->idle,1);
    add(L"  Dial "); outcomes(&t->dial,1);
    if (t->requested) {
        add(L"\nID "); number(t->has_id); add(L"  "); number(t->ms); add(L"ms  Why "); number(t->why);
        add(L"\nSetup "); number(s->setup); add(L"  Alert "); number(s->alert);
        add(L"\nState/T/M "); number(s->best_state); add(L"/"); number(s->best_type); add(L"/"); number(s->best_mode);
        add(L"\nIP+LTE "); number(s->ip_lte); add(L"  Talk "); number(s->connected);
        add(L"\nTalk "); number(s->talk); add(L"  End "); number(s->ended); add(L"  Why "); number(s->reason);
        add(L"\nStop "); outcomes(&t->end,1);
#if STATUS_PROBE == 39
        add(t->manual ? L" UI" : t->timer ? L" auto" : L"");
#else
        add(t->manual ? L" tap" : t->timer ? L" auto" : L"");
#endif
        add(L"  Idle "); number(t->empty);
        add(L"\nEvents "); number(s->events); add(L"  Bad "); number(s->bad); add(L"  Mix "); number(s->mixed|s->other);
    }
    add(L"\nRel "); number(t->released); add(L"/"); number(t->opened);
    if (t->requested) { add(L"  Gap "); number(s->gap); }
}
#elif STATUS_PROBE == 35
static void format_status(void) {
    const CallWatch *s=&app.watch;
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"QMI load error "); number(app.loader_error); return;
    }
    if (app.exit_code==1) add(L"No usable call list");
    else if (s->mixed) add(L"Ambiguous calls");
    else if (s->other) add(L"Other call ignored");
    else if (s->connected) add(L"IP voice on LTE");
    else if (s->legacy) add(L"GSM/UMTS voice");
    else if (s->talk) add(L"Other voice mode");
    else if (s->seen) add(L"No talk observed");
    else add(L"No call observed");
    add(L"\nFirst "); outcomes(&s->first,1);
    add(L"  Lists "); number(s->lists); add(L"/"); number(s->polls);
    add(L"\nEvents "); number(s->events); add(L"  Bad "); number(s->bad);
    add(L"  Miss "); number(s->missing);
    add(L"\nSetup "); number(s->setup); add(L"  Alert "); number(s->alert);
    add(L"\nTalk "); number(s->talk); add(L"  End "); number(s->ended);
    add(L"\nState/T/M "); number(s->best_state); add(L"/");
    number(s->best_type); add(L"/"); number(s->best_mode);
    add(L"\nIP+LTE "); number(s->ip_lte); add(L"  Talk "); number(s->connected);
    add(L"\nG/U talk "); number(s->legacy); add(L"  Why "); number(s->reason);
    add(L"\nms "); number(s->elapsed); add(L"  Gap "); number(s->gap);
    add(L"\nRel "); number(s->release); add(L"  Exit "); number(app.exit_code);
}
#elif STATUS_PROBE >= 32
static void local_result(U32 rc) {
    if (rc==UNKNOWN) add(L"-");
    else if (!rc) add(L"OK");
    else { add(L"E"); number(rc); }
}
#if STATUS_PROBE == 34
static void done(U32 ok) {
    if (ok==UNKNOWN) add(L"-");
    else add(ok ? L"OK" : L"fail");
}
static void format_status(void) {
    const Paired *s=&app.paired;
    const Managed *m=&s->cm;
    add(app.exit_code==4 ? L"CHECK CLEANUP " : L"Win IMS v4  ");
    add(L"Exit "); number(app.exit_code);
    if (app.exit_code>=10) {
        add(L"\nLoader "); number(app.loader_error);
        add(L" File "); number(app.file_error); return;
    }
    add(L"\nGate "); add(s->gate ? s->gate : L"-");
    add(L"\nCM "); local_result(m->pre);
    add(L"  Pair "); outcomes(s->create,2);
    if (m->pre==0) {
        add(L"\nAdd "); local_result(m->add); add(L"  Own "); local_result(m->own);
        add(L"\nFind "); local_result(m->find); add(L" N"); number(m->seen);
        add(L"  Up "); local_result(m->acquire);
        if (m->acquire==0) {
            add(L"\nLink "); number(m->channel); add(L" P"); number(m->profile);
            add(L"  ims "); number(m->ims); add(L" R"); number(m->samples);
            add(L"\nWin "); number(m->windows); add(L"  Bind "); local_result(m->bind);
            add(L"\nPCO "); number(m->pco); add(L" IM "); number(m->im);
            add(L"  4/N "); number(m->v4); add(L"/"); number(m->names);
        }
        add(L"\nRel "); local_result(m->release); add(L"/"); local_result(m->close);
        add(L"  Del "); local_result(m->drop); add(L"/"); local_result(m->clean);
    }
    add(L"\nDrop "); outcomes(s->drop+1,1); add(L"/"); outcomes(s->drop,1);
    add(L" Lists "); done(s->restored);
    add(L"\nP1 "); done(s->primary); add(L" Rt "); done(s->route);
    add(L" Q"); number(s->closed); add(L"/"); number(s->opened);
}
#elif STATUS_PROBE == 33
static void show_option(const IfRead *v) {
    switch (v->kind) {
    case OPEN_ERROR: add(L"O"); number(v->detail); break;
    case SET_ERROR: add(L"S"); number(v->detail); break;
    case GET_ERROR: add(L"G"); number(v->detail); break;
    case SHORT_VALUE: add(L"L"); number(v->detail); break;
    case ZERO_INDEX: add(L"Z"); break;
    case NATIVE_INDEX: add(L"H"); break;
    case NETWORK_INDEX: add(L"N"); break;
    case BOTH_ORDERS: add(L"B"); break;
    case OTHER_INDEX: add(L"X"); break;
    default: add(L"-"); break;
    }
}
static void show_bind(const BindTrial *t) {
    show_option(&t->before); add(L"  "); local_result(t->bind);
    add(L"  "); show_option(&t->after);
}
static void format_status(void) {
    const HostPath *s=&app.path;
    add(L"Socket IF  Exit "); number(app.exit_code);
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"\nQMI loader E"); number(app.loader_error); return;
    }
    add(L"\nWDS "); outcomes(&s->runtime,1); add(L"  P1 "); local_result(s->p1);
    add(L"\nIP "); local_result(s->tables); add(L"  Pairs "); number(s->pairs);
    add(L"/"); number(s->idle);
    add(L"\nv4 "); local_result(s->v4); add(L"  Map/up "); number(s->matched);
    add(L"/"); number(s->live); add(L"  I");
    if (s->spare_row==UNKNOWN) add(L"-"); else number(s->spare_row);
    add(L"\nPre  Bind  Post");
    add(L"\nP1  "); show_bind(&s->primary);
    add(L"\nIdle  "); show_bind(&s->idle_test);
    if (s->startup && s->startup!=UNKNOWN) {
        add(L"\nWinsock "); local_result(s->startup);
    } else {
        add(L"\nBind first "); local_result(s->wild);
        add(L"\nP1/I/P1  "); show_option(&s->first); add(L"/"); show_option(&s->second);
        add(L"/"); show_option(&s->back);
    }
    add(L"\nClose "); local_result(s->close); add(L"  Rel ");
    number(s->released); add(L"/"); number(s->opened);
}
#else
static void format_status(void) {
    const HostPath *s=&app.path;
    add(L"Host path  Exit "); number(app.exit_code);
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"\nQMI loader E"); number(app.loader_error); return;
    }
    add(L"\nWDS "); outcomes(&s->runtime,1); add(L"  P1 "); local_result(s->p1);
    add(L"\nIP tables "); local_result(s->tables);
    add(L"\nPairs "); number(s->pairs); add(L"  Idle "); number(s->idle);
    add(L"\nWWAN "); local_result(s->list); add(L"  N "); number(s->count);
    add(L"\nMapped "); number(s->mapped); add(L"  Live "); number(s->live);
    add(L"\nUDP P1 IF "); local_result(s->primary_if);
    add(L"\nP1 bind "); local_result(s->bind);
    add(L"\nSpare IF "); local_result(s->spare_if);
    add(L"\nClose "); local_result(s->close); add(L"  Rel ");
    number(s->released); add(L"/"); number(s->opened);
}
#endif
#elif STATUS_PROBE == 31
static void pair_check(U32 n) {
    if (n==UNKNOWN) add(L"-");
    else add(n ? L"OK" : L"fail");
}
static void format_status(void) {
    const Paired *s=&app.paired;
    add(s->uncertain ? L"CHECK CLEANUP" : L"IPv4 pair");
    add(L"  Exit "); number(app.exit_code);
    add(L"\nGate "); add(s->gate ? s->gate : L"-");
    add(L"\nRead "); number(s->read[0]); add(L"/"); number(s->read[1]);
    add(L"\n3GPP "); outcomes(s->create,1); add(L"  3GPP2 "); outcomes(s->create+1,1);
    add(L"\n1.16 A/B "); pair_check(s->match[0]); add(L"/"); pair_check(s->match[1]);
    add(L"\n4.19 A/B "); pair_check(s->match[2]); add(L"/"); pair_check(s->match[3]);
    add(L"\nDrop B "); outcomes(s->drop+1,1); add(L"  A "); outcomes(s->drop,1);
    add(L"\nLists "); pair_check(s->restored);
    add(L"\nP1 "); pair_check(s->primary); add(L"  Route "); pair_check(s->route);
    add(L"\nRelease "); number(s->closed); add(L"/"); number(s->opened);
}
#elif STATUS_PROBE == 30
static void profile_result(const Outcome *o) {
    outcomes(o,1);
    if (o->has_detail) { add(L" X"); number(o->detail); }
}
static void system_rows(const DataRows *r) {
    if (!r->valid) { add(L"?"); return; }
    number(r->count); add(L"/"); number(r->lte); add(L"/"); number(r->other);
}
static void condition(U32 n) {
    if (n==UNKNOWN) add(L"-");
    else add(n ? L"OK" : L"fail");
}
static void format_status(void) {
    const Secondary *s=&app.secondary;
    add(s->uncertain ? L"CHECK CLEANUP" : L"3GPP2 test");
    add(L"  Exit "); number(app.exit_code);
    add(L"\nGate "); add(s->gate ? s->gate : L"-");
    add(L"\nRows / LTE / other");
    add(L"\n1.16 "); system_rows(&s->sys[0]);
    add(L"   4.19 "); system_rows(&s->sys[1]);
    add(L"\nCreate "); profile_result(&s->create);
    add(L"\nNew "); number(s->unique); add(L"  Own "); number(s->owned);
    add(L"\nv4 "); number(s->v4); add(L"  Label "); number(s->label);
    add(L"\nDrop "); profile_result(&s->drop); add(L"  Lists "); condition(s->restored);
    add(L"\nP1 "); condition(s->primary); add(L"  Route "); condition(s->route);
    add(L"\nRelease "); number(s->closed); add(L"/"); number(s->opened);
    if (s->last.state && s->last.state!=ACCEPTED) {
        add(L"  "); outcomes(&s->last,1);
    }
}
#elif STATUS_PROBE == 29
static void measured(const Outcome *o,U32 value) {
    if (o->state==ACCEPTED) number(value);
    else outcomes(o,1);
}
static void count_or_bound(int complete,U32 n) {
    if (complete) number(n);
    else if (n) { number(n); add(L"+"); }
    else add(L"?");
}
static void format_status(void) {
    const ProfileCheck *s=&app.check;
    const WdsSide *a=&s->control,*b=&s->primary;
    add(L"1.16 / 4.19  Exit "); number(app.exit_code);
    add(L"\nLink "); measured(&a->status,a->link); add(L"/"); measured(&b->status,b->link);
    add(L"\nLTE row "); measured(&a->system,a->lte); add(L"/"); measured(&b->system,b->lte);
    add(L"\nP1-5 only "); measured(&s->gpp,s->baseline);
    add(L"\n3GPP2 "); measured(&a->list,a->count); add(L"/"); measured(&b->list,b->count);
    add(L"  Same ");
    if (a->list.state==ACCEPTED && b->list.state==ACCEPTED) number(s->equal);
    else add(L"?");
    add(L"\nRead "); number(s->read); add(L"/"); measured(&a->list,a->count);
    if (s->capped) add(L"  Limit");
    else if (s->first_error.state!=SKIPPED && s->first_error.state!=ACCEPTED) {
        add(L"  "); outcomes(&s->first_error,1);
    }
    int full=a->list.state==ACCEPTED && s->read==a->count;
    add(L"\nMissing "); number(full ? s->missing : UNKNOWN);
    add(L"\nims v4 "); count_or_bound(full && !s->missing,s->matches);
    add(L"  Off "); count_or_bound(full && !s->missing,s->disabled);
    add(L"\nAPN dual "); count_or_bound(full && !s->missing,s->placeholders);
    add(L"\nRelease ");
    if (s->release_error) error_code(s->release_error);
    else { number(s->closed); add(L"/"); number(s->opened); }
}
#elif STATUS_PROBE >= 24
#if STATUS_PROBE >= 25
static void show_limit(const Throttle *v) {
    if (v->result.state==ACCEPTED) number(v->limited);
    else outcomes(&v->result,1);
}
#endif
static void session_result(const Outcome *r) {
    outcomes(r,1);
    if (r->has_detail) { add(L" X"); number(r->detail); }
}

#if STATUS_PROBE >= 27
enum Column { PCO, IM, EQUAL, V4, NAMES, V6, MAIN, TRIAL };
static void series(const Session *s,enum Column col) {
    int counts=col==V4 || col==V6 || col==NAMES;
    for (U32 k=0;k<SAMPLES;++k) {
        const Sample *v=&s->samples[k];
        if (counts && k) add(L"/");
        if (k>=s->observed) { add(L"-"); continue; }
        switch (col) {
        case PCO: number(v->proxy.pco); break;
        case IM: number(v->im); break;
        case EQUAL: number(v->equal); break;
        case V4: number(v->proxy.v4); break;
        case NAMES: number(v->proxy.names); break;
        case V6: number(v->proxy.v6); break;
        case MAIN: number(v->main_match); break;
        case TRIAL: number(v->trial_match); break;
        }
    }
}

static void sample_status(const Session *s) {
    add(L"  Read "); number(s->observed);
    add(L"\nPCO "); series(s,PCO); add(L" IM "); series(s,IM); add(L" Eq "); series(s,EQUAL);
    add(L"\nProxy4 "); series(s,V4); add(L" N "); series(s,NAMES);
    add(L"\nV6 "); series(s,V6);
    if (s->observed==SAMPLES) {
        add(L"  t "); number(s->read_ms); add(L"ms");
    } else {
        const Link *r=&s->live;
        add(L" L");
        if (r->result[0].state==ACCEPTED) number(r->link);
        else outcomes(r->result,1);
        add(L" "); outcomes(r->result+1,1);
    }
    add(L"\nWin P1 "); series(s,MAIN); add(L" P"); number(s->slot);
    add(L" "); series(s,TRIAL);
    add(L"\nIMSA "); outcomes(s->imsa.result,2);
    add(L" R"); number(s->imsa.registered); add(L"/"); number(s->imsa.registration);
    add(L" V"); number(s->imsa.voice);
}
#endif

static void format_status(void) {
    const Session *s=&app.session;
    if (s->issue || s->pending) add(L"CHECK CLEANUP");
#if STATUS_PROBE == 28
    else if (s->attempted) { add(L"IMS v4 only P"); number(s->slot); }
#elif STATUS_PROBE == 27
    else if (s->attempted) { add(L"IMS v4 P"); number(s->slot); }
#elif STATUS_PROBE == 26
    else if (s->attempted) add(L"IMS v4 E1 1.16");
#elif STATUS_PROBE == 25
    else if (s->attempted) add(L"IMS v6 E1 1.16");
#else
    else if (s->attempted) add(L"IMS v6 1.16");
#endif
    else add(L"No start");
    add(L"  Exit "); number(app.exit_code);
    if (!s->gate) {
        if (app.exit_code==15) add(L"\nLocal log error");
        else { add(L"\nLoader "); number(app.loader_error); }
        return;
    }
#if STATUS_PROBE >= 27
    if (s->start.state!=ACCEPTED) {
#endif
    add(L"\nGate "); add(s->gate);
    if (!s->attempted && s->last.state>=TRANSPORT && s->last.state!=ACCEPTED) {
        add(L" "); session_result(&s->last);
    }
#if STATUS_PROBE >= 25
    if (s->limits[0].result.state) {
        add(s->attempted ? L"  Limit " : L"\nLimit "); show_limit(s->limits);
        add(L"/"); show_limit(s->limits+1);
    }
#endif
    if (s->create.state) {
        add(L"\nTemp "); session_result(&s->create);
        if (s->slot) {
            add(L" P"); number(s->slot); add(L" Verified "); number(s->verified);
        }
    }
#if STATUS_PROBE >= 27
    }
#endif
    if (s->attempted) {
        add(L"\nStart "); session_result(&s->start);
#if STATUS_PROBE >= 25
        add(L"  "); number(s->elapsed); add(L"ms");
#endif
        if (s->start.state==REJECTED) {
            add(L"\nReason "); number(s->simple); add(L"  ");
            number(s->domain); add(L"/");
            if (s->verbose==UNKNOWN) add(L"?");
            else error_code((S32)(short)s->verbose);
        }
        if (s->start.state==ACCEPTED) {
#if STATUS_PROBE >= 27
            sample_status(s);
#else
            const Link *r=&s->live;
            add(L"  L");
            if (r->result[0].state==ACCEPTED) number(r->link);
            else outcomes(r->result,1);
            add(L"  "); outcomes(r->result+1,1);
            add(L"\nIMS "); number(r->apn_ims); add(L" P"); number(r->profile);
            add(L" F"); number(r->family); add(L" IP"); number(r->address);
            add(L"\nPCO "); number(r->proxy.pco); add(L"  IM "); number(r->im);
            add(L"\nProxy 4/6/N "); number(r->proxy.v4); add(L"/");
            number(r->proxy.v6); add(L"/"); number(r->proxy.names);
#endif
        }
        add(L"\nStop "); outcomes(&s->stop,1); add(L"  Down "); number(s->down);
    }
    if (s->slot || s->issue) {
        add(L"\nDrop "); session_result(&s->remove);
        add(L"  List "); number(s->restored);
    }
    if (s->create.state) {
        add(L"\nP1 "); add(s->base ? L"OK" : L"check");
        add(L" Route "); add(s->route ? L"OK" : L"check");
    }
    add(L"\nRel ");
    add(s->before.release_fail || s->after.release_fail || s->released!=s->opened ?
        L"err" : (s->opened ? L"OK" : L"-"));
    if (app.exit_code==4) add(L"  Do not retry");
}
#elif STATUS_PROBE == 23
static void pair_label(const Side *p) {
    number(p->index+1); add(L"."); number(p->index+FIRST_MBB);
}

static void sample_codes(const Side *p,U32 kind) {
    if (p->error[kind]) { add(L"E"); error_code(p->error[kind]); }
    else if (!kind) outcomes(p->ims,2);
    else if (kind==1) outcomes(p->imsa.result,2);
    else if (p->sms.state==ACCEPTED) { add(L"R"); number(p->registered); }
    else outcomes(&p->sms,1);
}

static void format_status(void) {
    const Active *s=&app.active;
    const Links *w=&s->start;
    if (app.loader_error || app.missing_export) {
        add(L"Loader "); number(app.loader_error);
    } else if (!w->listed) {
        add(L"WDS list "); error_code(w->lookup);
    } else {
        add(L"16-19 ");
        for (U32 i=0;i<MBB_COUNT;++i) {
            const Link *r=w->channel+i;
            if (i) add(L"/");
            if (r->result[0].state==ACCEPTED) number(r->link);
            else if (r->open_error) { add(L"E"); error_code(r->open_error); }
            else outcomes(r->result,1);
        }
        if (!s->paired) {
            add(L"\nNo comparison");
            for (U32 i=0;i<MBB_COUNT;++i) {
                const Link *r=w->channel+i;
                if (r->link!=2) continue;
                add(L"\n"); number(FIRST_MBB+i); add(L" "); outcomes(r->result+1,1);
                add(L" P"); number(r->profile); add(L" F"); number(r->family);
            }
        } else {
            const Side *a=s->side,*c=a+1;
            const Link *r=w->channel+a->index;
            add(L"\nA "); pair_label(a); add(L"  C "); pair_label(c);
            add(L"\nA "); outcomes(r->result+1,1);
            add(L" P"); number(r->profile); add(L" F"); number(r->family);
            add(L" I"); number(r->im); add(L" PCO"); number(r->proxy.pco);
            add(L"\nProxy 4/6/N "); number(r->proxy.v4); add(L"/");
            number(r->proxy.v6); add(L"/"); number(r->proxy.names);
            for (U32 k=0;k<2;++k) {
                const Side *p=s->side+k;
                add(k ? L"\nC IMS " : L"\nA IMS "); sample_codes(p,0);
                add(L" Flag "); number(p->volte);
            }
            for (U32 k=0;k<2;++k) {
                const Side *p=s->side+k;
                add(k ? L"\nC IMSA " : L"\nA IMSA "); sample_codes(p,1);
            }
            add(L"\nA Reg "); number(a->imsa.registered); add(L"/");
            number(a->imsa.registration); add(L" Voice "); number(a->imsa.voice);
            add(L"/"); number(a->imsa.rat);
            add(L"\nWMS A/C "); sample_codes(a,2); add(L"/"); sample_codes(c,2);
            add(L"\nEnd ");
            add(s->checked==SAME ? L"same" : s->checked==CHANGED ? L"diff" :
                s->checked==INCOMPLETE ? L"?" : L"-");
        }
    }
    if (!s->paired) add(L"\n");
    add(L" Rel ");
    if (w->release_fail || s->end.release_fail || s->release_fail) add(L"err");
    else add(w->opened ? L"OK" : L"-");
    add(L" Exit "); number(app.exit_code);
}
#elif STATUS_PROBE >= 21
static void format_status(void) {
    const Links *s=&app.links;
    const WindowsLinks *w=&s->win;
    add(L"Cell up/all ");
    if (w->if_error) { add(L"E"); number(w->if_error); }
    else {
        number(w->up); add(L"/"); number(w->total);
#if STATUS_PROBE == 22
        add(L"\nHW "); number(w->hardware); add(L"  Filter "); number(w->filter);
        add(L"\nStack up/all ");
        if (w->stack_error) { add(L"E"); number(w->stack_error); }
        else { number(w->both_up); add(L"/"); number(w->pairs); }
#endif
        add(L"\nDefault v4/v6 ");
        if (w->route_error) { add(L"E"); number(w->route_error); }
        else { number(w->v4); add(L"/"); number(w->v6); }
    }
    if (app.loader_error || app.missing_export) {
        add(L"\nLoader "); number(app.loader_error);
    } else if (!s->listed) {
        if (s->lookup) { add(L"\nList error "); error_code(s->lookup); }
        else add(L"\nList incomplete");
    } else {
        add(L"\nQMUX "); number(s->matched); add(L"  WDS "); number(s->listed);
        for (U32 i=0;i<MBB_COUNT;++i) {
            const Link *r=s->channel+i;
            add(L"\n");
#if STATUS_PROBE == 22
            if (r->present==1) { number(r->transport); add(L"."); }
#endif
            number(FIRST_MBB+i); add(L" ");
            if (!r->present) add(L"absent");
            else if (r->present>1) add(L"duplicate");
#if STATUS_PROBE == 22
            else if (r->transport!=i+1 || r->version!=1) {
                add(L"skip v"); number(r->version);
            }
#endif
            else if (r->open_error) { add(L"Open "); error_code(r->open_error); }
            else if (!r->opened) add(L"-");
            else {
                if (r->result[0].state==ACCEPTED) { add(L"L"); number(r->link); }
                else outcomes(r->result,1);
                add(L"  "); outcomes(r->result+1,1);
                if (r->result[1].state==ACCEPTED) {
                    add(L" P"); number(r->profile);
                    add(L" F"); number(r->family);
                    add(L" I"); number(r->im);
                }
            }
        }
    }
    add(L"\nL2 up  P slot  F IP  I IM");
    add(L"\nRel ");
    if (s->release_fail) {
        number(s->release_fail); add(L" err ");
        error_code(s->channel[s->release_fail-FIRST_MBB].release);
    } else add(s->opened ? L"OK" : L"-");
    add(L"  Exit "); number(app.exit_code);
}
#elif STATUS_PROBE == 20
static void format_status(void) {
    const Profiles *s=&app.profiles;
    const Wds *w=&s->channel;
    add(L"925 SG MBB ");
    if (app.radio.file_errors[0]) {
        add(L"E"); number(app.radio.file_errors[0]);
    } else add(app.radio.files[0] ? L"same" : L"diff");
    if (!w->opened) {
        if (app.loader_error || app.missing_export) {
            add(L"\nLoader "); number(app.loader_error);
        } else {
            add(L"\nLookup "); error_code(w->lookup);
            add(L"  Open "); error_code(w->open_error);
        }
    } else {
        add(L"\nWDS "); number(w->transport); add(L"."); number(w->instance);
        add(L"  List "); outcomes(&s->list,1);
        if (s->list.state==ACCEPTED) {
            add(L" "); number(s->total);
            for (U32 i=0;i<s->selected;++i) {
                const Profile *p=&s->slot[i];
                add(L"\nP"); number(s->index[i]); add(L" ");
                outcomes(&p->result,1);
                if (p->result.state!=ACCEPTED) continue;
                add(p->pdp==3 ? L" v4v6 " : p->pdp==2 ? L" v6 " :
                    p->pdp==1 ? L" PPP " : !p->pdp ? L" v4 " : L" ? ");
                add(p->apn==APN_LITERAL ? L"APN" : p->apn==APN_CASE ? L"apn~" :
                    p->apn==APN_IMS ? L"ims" : p->apn==APN_OTHER ? L"other" :
                    p->apn==APN_EMPTY ? L"empty" : L"?");
                if (p->disabled==1) add(L" off");
            }
        }
    }
    add(L"\nRel ");
    if (w->opened) error_code(w->release_error); else add(L"-");
    add(L"  Exit "); number(app.exit_code);
}
#elif STATUS_PROBE == 19
static void sample(const Startup *s,U32 i) {
    const Snapshot *p=s->samples+i;
    add(i ? L"\nPost 26 " : L"\nPre 26 "); outcomes(s->manager+i,1);
    add(L"  Test "); number(s->mode[i]);
    add(L"\n20/21 "); outcomes(p->result,2);
    if (p->result[0].state==ACCEPTED || p->result[1].state==ACCEPTED) {
        add(L"\nR "); number(p->registered); add(L"/"); number(p->registration);
        add(L"  V "); number(p->voice); add(L"/"); number(p->rat);
    }
}
static void format_status(void) {
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"QCCI load error "); number(app.loader_error); return;
    }
    Startup *s=&app.startup;
    add(L"IPC IMS/A "); error_code(s->connect[0]); add(L"/"); error_code(s->connect[1]);
    sample(s,0);
    for (U32 i=0;i<2;++i) {
        add(i ? L"\nIMSA 22 " : L"\nIMS 2A "); outcomes(s->on+i,1);
        add(L"  Off "); outcomes(s->off+i,1);
    }
    add(L"\nWait "); number(s->waited); add(L"  Events ");
    for (U32 i=0;i<3;++i) { if (i) add(L"/"); number(s->count[i]); }
    sample(s,1);
    add(L"\nRel ");
    for (U32 i=0;i<2;++i) {
        if (i) add(L"/");
        if (s->opened[i]) error_code(s->release[i]); else add(L"-");
    }
    add(L"  Exit "); number(app.exit_code);
}
#elif STATUS_PROBE == 17 || STATUS_PROBE == 18
static void step(U32 n) {
    if (n==UNKNOWN) add(L"-");
    else if (!n) add(L"OK");
    else { add(L"E"); number(n); }
}
#if STATUS_PROBE == 18
static void pair(U32 d,U32 r) { step(d); add(L"/"); step(r); }
static void format_status(void) {
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"QCCI load error "); number(app.loader_error); add(L"\nSkipped publication.");
        return;
    }
    Comparison *c=&app.comparison;
    Watch *d=c->ports,*r=d+1;
    const Wide *labels[]={L"Pre",L"DCM",L"Both",L"Post"};
    U32 selected=UNKNOWN;
    add(L"IMSA N"); number(d->node); add(L"  D/R "); number(d->before);
    add(L"/"); number(r->before);
    for (U32 i=0;i<PHASES;++i) {
        const Snapshot *s=&c->samples[i];
        add(L"\n"); add(labels[i]); add(L"  "); outcomes(s->result,2);
        if (selected==UNKNOWN && (s->result[0].state==ACCEPTED ||
                                  s->result[1].state==ACCEPTED)) selected=i;
    }
    if (selected!=UNKNOWN) {
        const Snapshot *s=&c->samples[selected];
        add(L"\n"); add(labels[selected]); add(L" R "); number(s->registered);
        add(L"/"); number(s->registration); add(L" V "); number(s->voice);
        add(L"/"); number(s->rat);
    }
    if (c->first<2) {
        Watch *w=&c->ports[c->first];
        add(c->first ? L"\nRTP" : L"\nDCM");
        add(c->phase==BOTH ? L" in B" : L" in D");
        if (w->wait==WAIT_LATE) add(L" late");
        else { add(L"  Msg "); number(w->message); }
    } else if (d->publish==UNKNOWN) {
        add(L"\nSkipped");
        if (c->connect) { add(L"  QCCI "); error_code(c->connect); }
    } else if (c->first==2) add(L"\nNo packet observed");
    else add(L"\nWait incomplete");
    add(L"\nAdd "); pair(d->publish,r->publish);
    add(L"   Drop "); pair(d->withdraw,r->withdraw);
    add(L"\nClose "); pair(d->close,r->close);
    add(L"  After "); number(d->after); add(L"/"); number(r->after);
    add(L"\nErr "); number(d->error); add(L"/"); number(r->error);
    add(L"  Rel "); if (c->opened) error_code(c->release); else add(L"-");
    add(L"  Exit "); number(app.exit_code);
    if (c->unsafe) add(L"\nStop. Restart phone.");
}
#else
static void format_status(void) {
    Watch *w=&app.watch;
    add(L"IMSA "); number(w->imsa); add(L"   Node "); number(w->node);
    add(L"\nDCM before "); number(w->before);
    add(L"\nPublish "); step(w->publish);
    add(L"\nDuring "); number(w->during); add(L"   Node "); number(w->local);
    add(L"\nWait "); add(w->wait==WAIT_IDLE ? L"idle" :
                      w->wait==WAIT_PACKET ? L"data" : w->wait==WAIT_LATE ? L"late" : L"-");
    add(L"   Read "); step(w->read);
    add(L"\nPeer0 "); number(w->peer0); add(L"   Req "); number(w->request);
    add(L"\nMsg dec "); number(w->message); add(L"   PDP "); number(w->activate);
    add(L"\nWithdraw "); step(w->withdraw);
    add(L"   Close "); step(w->close);
    add(L"\nDCM after "); number(w->after);
    add(L"\nError "); number(w->error); add(L"   Exit "); number(app.exit_code);
    if (w->publish!=UNKNOWN && (w->withdraw || w->close || w->after!=0))
        add(L"\nStop. Restart phone.");
    else if (w->publish==UNKNOWN) add(L"\nSkipped publication.");
}
#endif
#elif STATUS_PROBE >= 13 && STATUS_PROBE <= 16
static void hex_code(U32 n) {
    Wide v[9];
    for (U32 i=0;i<8;++i) v[i]=L"0123456789ABCDEF"[(n>>(28-4*i))&15];
    v[8]=0;
    add(v);
}
#if STATUS_PROBE != 16
static void readback(const Wide *label,const Readback *o) {
    add(label);
    switch (o->state) {
    case NONE: add(L"-"); return;
    case SUCCESS: add(L"OK"); return;
    case NO_REPLY: add(L"timeout"); return;
    case BAD_REPLY: add(L"bad "); number(o->bytes); return;
    case LOAD_ERR: add(L"W"); number(o->code); return;
    case INIT_ERR: add(L"H"); break;
    case SUBMIT_ERR: add(L"S"); break;
    case RESULT_ERR: add(L"E"); break;
    }
    hex_code(o->code);
}
#endif
static void link(const Direct *d) {
    if (!d->opened) { add(L"-"); return; }
    number(d->transport); add(L"."); number(d->instance);
}
#if STATUS_PROBE >= 15
static void match(const Wide *label,const Radio *r,U32 index) {
    add(label);
    U32 err=r->file_errors[index];
    if (!err) add(r->files[index] ? L"same" : L"diff");
    else if (err<65536) { add(L"W"); number(err); }
    else { add(L"H"); hex_code(err); }
}
#if STATUS_PROBE == 16
static void release_result(const Direct *d) {
    if (d->opened) error_code(d->release); else add(L"-");
}
static void format_status(void) {
    const Radio *r=&app.radio;
    const Outcome *v=r->voice.replies;
    match(L"925 SG modem ",r,0);
    add(L"\nDMS "); link(&r->dms); add(L"  23 "); outcomes(r->dms.replies,1);
    add(L"\nRev 14.15.000 "); number(r->revision);
    add(L"\nVOICE "); link(&r->voice); add(L"  TTY "); outcomes(v,1);
    add(L"  "); number(r->tty);
    add(L"\nFields 41 "); outcomes(v+1,1); add(L"  T/D ");
    number(r->tty_selector); add(L"/"); number(r->domain_selector);
    add(L"\nFields 2F "); outcomes(v+2,1); add(L"  Info "); number(r->info);
    add(L"\nFields 20 "); outcomes(v+3,1);
    add(L"\nType "); number(r->type); add(L"   Service "); number(r->service);
    add(L"\nAudio "); number(r->audio); add(L"   Video "); number(r->video);
    add(L"\nRel "); release_result(&r->dms); add(L"/"); release_result(&r->voice);
    add(L"  Exit "); number(app.exit_code);
}
#else
static void format_status(void) {
    const Radio *r=&app.radio;
    const Readback *w=&r->reads[CARD_INFO];
    readback(L"RIL ",&r->start); readback(L"  Radio ",&r->reads[EQUIPMENT]);
    readback(L"\nCard ",w); add(L"   Apps "); number(w->apps.total);
    add(L"\nMF "); number(w->apps.mf); add(L"  USIM "); number(w->apps.usim);
    add(L"  ISIM "); number(w->apps.isim);
    match(L"\n925 SG  WMRil ",r,0);
    match(L"\nQCCI ",r,1); match(L"\nProxy ",r,2);
    add(L"\nVOICE "); link(&r->voice); add(L"  2F "); outcomes(r->voice.replies,1);
    add(L"\nCalls "); number(r->calls); add(L"   Talk "); number(r->speaking);
    add(L"\nIP "); number(r->ip); add(L"   LTE "); number(r->lte);
    add(L"\nIP+LTE "); number(r->ip_lte); add(L"   Talk "); number(r->connected);
    readback(L"\nClose ",&r->close); add(L"  Rel ");
    if (r->voice.opened) error_code(r->voice.release); else add(L"-");
    add(L"  Exit "); number(app.exit_code);
}
#endif
#elif STATUS_PROBE == 14
static void app_types(const Wide *label,const Card *card) {
    add(label); add(L" USIM "); number(card->usim); add(L"   ISIM "); number(card->isim);
}
static void format_status(void) {
    const Radio *r=&app.radio;
    const Readback *w=&r->reads[CARD_INFO];
    readback(L"RIL ",&r->start);
    readback(L"  Radio ",&r->reads[EQUIPMENT]);
    readback(L"\nCard ",w); add(L"   Apps "); number(w->apps.total);
    app_types(L"\nWin",&w->apps);
    readback(L"\nIMS ",&r->reads[IMS_STATUS]);
    add(L"  Mask "); number(r->reads[IMS_STATUS].value);
    add(L"\nUIM "); link(&r->uim); add(L"  "); outcomes(r->uim.replies,1);
    add(L"  Apps "); number(r->modem.total);
    app_types(L"\nQMI",&r->modem);
    add(L"\nReady U/I "); number(r->modem.usim_ready); add(L"/"); number(r->modem.isim_ready);
    add(L"\nWMS "); link(&r->wms); add(L"  48 "); outcomes(r->wms.replies,1);
    add(L"\nIMSA "); link(&r->imsa); add(L"  "); outcomes(r->imsa.replies,2);
    add(L"\nReg "); number(r->registered); add(L"/"); number(r->reg_state);
    add(L"   Voice "); number(r->voice); add(L"/"); number(r->rat);
    readback(L"\nClose ",&r->close);
    add(L"   Exit "); number(app.exit_code);
}
#else
static void released(const Direct *d) {
    if (d->opened) error_code(d->release); else add(L"-");
}
static void format_status(void) {
    const Radio *r=&app.radio;
    readback(L"RIL open ",&r->start);
    add(L"   Exit "); number(app.exit_code);
    readback(L"\nRadio ",&r->reads[EQUIPMENT]);
    readback(L"\nVoice 25 ",&r->reads[DM_VOICE]);
    readback(L"\nSIP 1 ",&r->reads[DM_T1]);
    readback(L"\nSMS 4 ",&r->reads[DM_SMS]);
    readback(L"\nIMS status ",&r->reads[IMS_STATUS]);
    add(L"\nSwitch "); number(r->reads[DM_VOICE].value);
    add(L"   Mask "); number(r->reads[IMS_STATUS].value);
    add(L"\nQMI IMS "); link(&r->ims); add(L"  Flag "); number(r->raw_switch);
    add(L"\n25/27/37 "); outcomes(r->ims.replies,3);
    add(L"\nWMS "); link(&r->wms); add(L"  48 "); outcomes(r->wms.replies,1);
    readback(L"\nClose ",&r->close);
    add(L"   Rel "); released(&r->ims); add(L"/"); released(&r->wms);
}
#endif
#elif STATUS_PROBE == 12
static void tally(U32 value,int known) {
    if (known) number(value);
    else add(L"?");
}

static void format_status(void) {
    static const Wide *const hints[]={L"?",L"other",L"ims",L"ims.*",L"mms",L"data",L"mms",L"shared",L"Ut",L"SOS",L"voice",L"data"};
    static const Wide *const labels[]={L"Data ID P1/all",L"IMS ID P2/all",L"Alt ID P2/all",L"Tag v P2/all",L"Tag m P2/all"};
    const Inventory *v=&app.inventory;
    const Roles *r=&app.roles;
    const Wds *w=&r->channel;
    const ApnRead *p=&r->reads[SLOT1], *q=&r->reads[SLOT2];
    int p1=has_key(p->group),p2=has_key(q->group);
    add(L"WDS ");
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"export " : L"load "); number(app.loader_error);
    } else if (w->opened) {
        number(w->transport); add(L"."); number(w->instance);
    } else if (w->open_error) { add(L"open "); error_code(w->open_error); }
    else if (w->lookup) { add(L"lookup "); error_code(w->lookup); }
    else add(L"no endpoint");
    add(L"   Exit "); number(app.exit_code);
    add(L"\nP1 "); show_result(&p->result);
    add(L"  P2 "); show_result(&q->result);
    add(L"  Diff "); tally(p->group!=q->group,p1 && p2);
    add(L"\nP2 APN "); add(hints[q->hint]); add(L"  Name "); add(hints[q->label]);
    add(L"\nCM "); number(v->types); add(L"/4  Read ");
    number(v->read); add(L"/"); number(v->listed);
    add(L"\nAPN P1/P2 "); tally(v->p1,v->read && p1); add(L"/");
    tally(v->p2,v->read && p2); add(L"  ? "); tally(v->unknown,v->read);
    for (U32 i=0;i<COUNT_KINDS;++i) {
        add(L"\n"); add(labels[i]); add(L"  ");
        tally(v->counts[i].matched,v->read && (i==DATA_ID ? p1 : p2));
        add(L"/"); tally(v->counts[i].total,v->read);
    }
    add(L"\nCM err ");
    if (v->error) status_code(v->error_kind,v->error); else number(0);
    add(L"  Release ");
    if (w->opened) error_code(w->release_error); else add(L"-");
}
#elif STATUS_PROBE == 11
static void apn_group(U32 id) {
    if (id==EMPTY_APN) add(L"empty");
    else if (id==UNUSABLE_APN) add(L"invalid");
    else if (!id) add(L"?");
    else { add(L"A"); number(id); }
}

static void format_status(void) {
    static const Wide *const short_names[]={L"P1",L"P2",L"Default",L"Attach"};
    static const Wide *const hint[]={L"?",L"other",L"ims",L"ims.*",L"mms",L"SG data",L"SG MMS",L"shared",L"SG Ut"};
    static const Wide *const types[]={L"v4",L"PPP",L"v6",L"v4v6"};
    static const Wide *const oem[]={L"none",L"data",L"IMS",L"Ut",L"other"};
    const Roles *r=&app.roles;
    const NameCheck *c=&app.names;
    const Wds *s=&r->channel;
    add(L"WDS ");
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"export " : L"load "); number(app.loader_error);
    } else if (s->opened) {
        number(s->transport); add(L"."); number(s->instance);
    } else if (s->open_error) { add(L"open "); error_code(s->open_error); }
    else if (s->lookup) { add(L"lookup "); error_code(s->lookup); }
    else add(L"no endpoint");
    add(L"   Exit "); number(app.exit_code);
    add(L"\nDefault slot  ");
    if (r->profile!=UNKNOWN) { add(L"P"); number(r->profile); }
    else show_result(&r->reads[DEFAULT_ID].result);
    for (U32 i=0;i<4;++i) {
        const ApnRead *v=&r->reads[i];
        add(L"\n"); add(short_names[i]); add(L"  "); show_result(&v->result);
        if (v->result.state==ACCEPTED) {
            add(L"  "); apn_group(v->group);
            add(L"  "); add(v->ip<4 ? types[v->ip] : L"?");
        }
    }
    add(L"\nP1 hint  "); add(hint[r->reads[SLOT1].hint]);
    add(L"\nP2 hint  "); add(hint[r->reads[SLOT2].hint]);
    add(L"\nNet ");
    if (c->load_error) status_code(L"E",c->load_error);
    else if (!c->init) add(L"init failed");
    else {
        show_record(&c->net);
        if (c->close) { add(L" Close "); status_code(L"X",c->close); }
        else if (c->config.group) { add(L"  "); apn_group(c->apn); add(L"  ID "); add(oem[c->oem]); }
        else if (c->config.tag) { add(L" Config "); show_record(&c->config); }
        else { add(L" Own "); show_record(&c->own); }
    }
    add(L"\nOTA "); number(r->ota); add(L"   Release ");
    if (s->opened) error_code(s->release_error); else add(L"-");
    add(L"\nSame A = same APN");
}
#elif STATUS_PROBE == 10
static void show_profile(const Profile *p,U32 index) {
    static const Wide *const labels[]={L"?",L"empty",L"no",L"yes"};
    static const Wide *const protocols[]={L"v4",L"PPP",L"v6",L"v4v6"};
    add(L"\nP"); number(index); add(L" "); show_result(&p->result);
    if (p->result.state!=ACCEPTED) return;
    add(L"   APN=ims "); add(labels[p->apn]);
    add(L"\nPDP "); add(p->pdp<4 ? protocols[p->pdp] : L"?");
    add(L"   Disabled "); number(p->disabled);
    add(L"\nPCO/DHCP/IM "); number(p->pco); add(L"/"); number(p->dhcp);
    add(L"/"); number(p->im);
}
static void format_status(void) {
    const Profiles *s=&app.profiles;
    const NameCheck *c=&app.names;
    add(L"WDS ");
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"export " : L"load "); number(app.loader_error);
    } else if (s->channel.opened) {
        number(s->channel.transport); add(L"."); number(s->channel.instance);
    } else if (s->channel.open_error) { add(L"open "); error_code(s->channel.open_error); }
    else if (s->channel.lookup) { add(L"lookup "); error_code(s->channel.lookup); }
    else add(L"no endpoint");
    add(L"   List "); show_result(&s->list);
    add(L"\nListed P1/P2 "); number(s->listed[0]); add(L"/"); number(s->listed[1]);
    show_profile(&s->slot[0],1);
    show_profile(&s->slot[1],2);
    add(L"\nCM ");
    if (c->load_error) status_code(L"E",c->load_error);
    else if (!c->init) add(L"init failed");
    else {
        add(L"Net/own "); show_record(&c->net); add(L"/"); show_record(&c->own);
        if (c->close) { add(L"\nClose "); status_code(L"X",c->close); }
        else { add(L"\nDummy "); show_record(&c->dummy); }
    }
    add(L"\nRelease ");
    if (s->channel.opened) error_code(s->channel.release_error); else add(L"-");
    add(L"   Exit "); number(app.exit_code);
}
#elif STATUS_PROBE == 9
static void show_setting(const Setting *s) {
    if (s->error==2 || s->error==3) add(L"absent");
    else if (s->error) status_code(L"E",s->error);
    else if (s->value>1) add(L"other");
    else number(s->value);
}
static void format_status(void) {
    const Routes *r=&app.routes;
    static const Wide *const labels[]={L"Net",L"Dummy",L"IMS v4",L"IMS v6",L"Net again"};
    add(L"CM ");
    if (r->load_error) status_code(L"E",r->load_error);
    else if (!r->init) add(L"init failed");
    else add(L"OK");
    add(L"    Exit "); number(app.exit_code);
    add(L"\nFirst / Direct");
    for (U32 i=0;i<5;++i) {
        add(L"\n"); add(labels[i]); add(L"   "); show_record(&r->first[i]);
        if (i<4) { add(L" / "); show_record(&r->direct[i]); }
    }
    add(L"\nC cell   W WiFi   O other");
    if (r->close) { add(L"\nClose "); status_code(L"X",r->close); }
    else add(L"\nSame # = same entry key");
    add(L"\nDefault toggle  "); show_setting(&r->toggle);
    add(L"\nDefault status  "); show_setting(&r->status);
}
#elif STATUS_PROBE == 8
static void format_status(void) {
    const Host *h=&app.host;
    static const Wide *const labels[]={L"IMSA", L"DCM", L"RTP"};
    static const Wide *const names[]={L"Internet", L"Dummy", L"IMS-ims-v4", L"IMS-ims-v6"};
    add(L"IPC any version");
    for (U32 i=0; i<3; ++i) {
        const CatalogRow *r=&h->directory[i];
        add(L"\n"); add(labels[i]); add(L"   ");
        if (r->ipc_error) status_code(L"E",r->ipc_error);
        else if (!r->count) add(L"-");
        else {
            add(L"v"); number(r->ipc_major); add(L"  N"); number(r->node);
            if (r->count>1) add(L"+");
        }
    }
    add(L"\nIPC open  "); status_code(L"E",h->open_error);
    for (U32 i=0; i<2; ++i) {
        const Notification *n=&h->wait[i];
        add(i ? L"\nData wait  " : L"\nEvent wait  ");
        if (n->error) status_code(L"E",n->error);
        else if (!n->issued) add(L"-");
        else add(n->aborted ? L"cancelled" : L"ready");
    }
    add(L"\nCM ");
    if (h->load_error) status_code(L"E",h->load_error);
    else if (!h->init) add(L"init failed");
    else add(L"OK");
    add(L"   Exit "); number(app.exit_code);
    for (U32 i=0; i<4; ++i) {
        const Candidate *c=&h->cm[i];
        add(L"\n"); add(names[i]); add(L"  ");
        if (!h->init || !c->attempted) add(L"-");
        else if (!c->session) status_code(L"E",c->error);
        else if (c->requirements) status_code(L"R",c->requirements);
        else if (c->result) status_code(L"C",c->result);
        else add(c->found ? L"handle" : L"no handle");
        if (c->close) { add(L" X"); number(c->close); }
    }
}
#elif STATUS_PROBE == 7
static void format_status(void) {
    add(L"QMUX / IPC    Exit "); number(app.exit_code);
    if (!app.saved) { add(L"  Log "); number(app.file_error); }
    for (U32 i=0; i<CATALOG_COUNT; ++i) {
        const CatalogRow *r=&app.catalog.rows[i];
        add(L"\n"); add(catalog_names[i]); add(L"   ");
        if (r->qm_error) { add(L"E"); number(r->qm_error); }
        else if (r->qm_skip) add(L"n/a");
        else { number(r->major); add(L"."); number(r->minor); }
        add(L"   ");
        if (r->ipc_error) { add(L"E"); number(r->ipc_error); }
        else if (!r->count) add(L"-");
        else {
            add(L"N"); number(r->node);
            if (r->count>1) add(L"+");
        }
    }
}
#else
static void endpoint(const ServiceReport *report,U32 index) {
    if (report->opened <= index) { add(L"-"); return; }
    number(report->routes[index].transport);
    add(L"."); number(report->routes[index].instance);
}

#if STATUS_PROBE == 6
static void values06(U32 reg,U32 state,U32 voice,U32 rat) {
    if (state != UNKNOWN) { add(L"  S"); number(state); }
    else { add(L"  R"); number(reg); }
    add(L" V"); number(voice); add(L"/"); number(rat);
}

static void format_status(void) {
    const Summary *s=&app.summary;
    const ServiceReport *r=&s->reports[IMSA];
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"Missing QMI function." : L"Cannot load qccium8960.dll.");
        add(L"\nWindows error "); number(app.loader_error);
        return;
    }
    add(L"LTE "); number(s->lte); add(L"   V/I/D ");
    number(s->lte_voice); add(L"/"); number(s->lte_ims); add(L"/"); number(s->lte_domain);
    if (!r->opened) {
        add(L"\nIMSA lookup "); error_code(r->lookup);
        add(L"   Listed "); number(r->returned);
    }
    for (U32 i=0; i<r->opened; ++i) {
        const Route *a=&r->routes[i];
        const Observation *o=&a->observation;
        add(L"\nIMSA "); endpoint(r,i);
        add(L"  On "); outcomes(&a->reads[2],1);
        add(L"  Off "); outcomes(&a->reads[5],1);
        add(L"\nPre "); outcomes(a->reads,2);
        values06(o->before_reg,o->before_state,o->before_voice,o->before_rat);
        add(L"\nPost "); outcomes(&a->reads[3],2);
        values06(a->registered,a->reg_status,a->voice_status,a->voice_rat);
        add(L"\nEvents R/S "); number(o->reg_count); add(L"/"); number(o->svc_count);
        add(L"  Bad "); number(o->invalid);
        add(L"\nLast"); values06(o->reg,UNKNOWN,o->voice,o->rat);
    }
    add(L"\nExit "); number(app.exit_code);
    if (s->first_open_error) { add(L"  Open "); error_code(s->first_open_error); }
    if (s->opened) { add(L"  Release "); error_code(s->release_error); }
    if (!app.saved) { add(L"  Log "); number(app.file_error); }
}
#elif defined(STATUS_PROBE)
static void format_status(void) {
    const Summary *s=&app.summary;
    const ServiceReport *r=s->reports;
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"Missing QMI function." : L"Cannot load qccium8960.dll.");
        add(L"\nWindows error "); number(app.loader_error);
    } else if (!s->opened) {
#if STATUS_PROBE == 5
        add(L"Services "); number(s->listed); add(L"/5");
        add(L"\nLookup N/V/I/A/W ");
        error_code(r[NAS].lookup); add(L"/"); error_code(r[VOICE].lookup);
        add(L"/"); error_code(r[IMS].lookup); add(L"/"); error_code(r[IMSA].lookup);
        add(L"/"); error_code(r[WMS].lookup);
#else
        add(L"Services "); number(s->listed); add(L"/4");
        add(L"\nNAS/WDS/WMS/IMSA ");
        error_code(r[NAS].lookup); add(L"/"); error_code(r[WDS].lookup);
        add(L"/"); error_code(r[WMS].lookup); add(L"/"); error_code(r[IMSA].lookup);
#endif
    } else {
        const Route *a=&r[IMSA].routes[0];
        add(L"LTE "); number(s->lte); add(L"   V/I/D ");
        number(s->lte_voice); add(L"/"); number(s->lte_ims); add(L"/"); number(s->lte_domain);
#if STATUS_PROBE == 5
        const Route *ims=&r[IMS].routes[0], *wms=&r[WMS].routes[0];
        add(L"\nNAS "); outcomes(r[NAS].routes[0].reads,3);
        add(L"   Net/PS "); number(s->reg); add(L"/"); number(s->ps);
        add(L"\nRAT "); number(s->rat); add(L"   V/S ");
        number(s->prefer_voice); add(L"/"); number(s->prefer_sms);
        add(L"\nVoice D/T "); outcomes(r[VOICE].routes[0].reads,2);
        add(L"\nPref "); number(s->preference[0]); add(L"   T field "); number(s->tty_field[1]);
        add(L"\nIMS "); endpoint(&r[IMS],0); add(L" "); outcomes(ims->reads,2);
        add(L"  Flag "); number(ims->volte);
        add(L"\nWMS "); endpoint(&r[WMS],0); add(L" "); outcomes(&wms->reads[1],2);
        add(L"\nReady "); outcomes(wms->reads,1); add(L"/"); outcomes(&wms->reads[3],1);
        add(L"   "); number(s->sms_ready[0]); add(L"/"); number(s->sms_ready[1]);
        add(L"\nSMS reg "); number(s->wms_registered); add(L"  Type "); number(s->wms_type);
        add(L"  Net "); number(s->wms_network);
#else
        add(L"   SMS "); number(s->lte_sms);
        add(L"\nNAS "); outcomes(r[NAS].routes[0].reads,2); add(L"   Net "); number(s->reg);
        add(L"\nCS/PS "); number(s->cs); add(L"/"); number(s->ps);
        add(L"   WDS "); outcomes(r[WDS].routes[0].reads,2);
        add(L"\nLink "); number(s->packet_status); add(L"   Attach=ims "); number(s->attach_ims);
        add(L"\nIP "); number(s->ip_type); add(L"   OTA "); number(s->ota);
        add(L"\nWMS "); endpoint(&r[WMS],0); add(L" "); outcomes(r[WMS].routes[0].reads,3);
        add(L"\nSMS reg "); number(s->wms_registered); add(L"   Type/cap ");
        number(s->wms_type); add(L"/"); number(s->wms_cap);
        add(L"\nWMS net "); number(s->wms_network); add(L"   LTE pref "); number(s->sms_pref);
#endif
        add(L"\nIMSA "); endpoint(&r[IMSA],0); add(L" "); outcomes(a->reads,2);
        if (a->reg_status!=UNKNOWN) { add(L"\nState "); number(a->reg_status); }
        else { add(L"\nReg "); number(a->registered); }
        add(L"   Voice "); number(a->voice_status); add(L"/"); number(a->voice_rat);
        add(L"\nGETs "); number(s->successes); add(L"/"); number(s->replies);
    }
    if (s->first_open_error) { add(L"\nOpen "); error_code(s->first_open_error); }
    if (s->release_error) { add(L"   Release "); error_code(s->release_error); }
    add(s->opened ? L"   Exit " : L"\nExit "); number(app.exit_code);
    if (!app.saved) { add(L"\nLog error "); number(app.file_error); }
}
#else
static void ims_row(const ServiceReport *report,U32 index,U32 count) {
    endpoint(report,index); add(L" ");
    outcomes(report->routes[index].reads,count);
}

static void values(const Route *ims,const Route *imsa) {
    add(L"\nVoLTE "); number(ims->volte);
    if (imsa->reg_status!=UNKNOWN) { add(L"  State "); number(imsa->reg_status); }
    else { add(L"  Reg "); number(imsa->registered); }
    add(L"  Voice "); number(imsa->voice_status);
    add(L"/"); number(imsa->voice_rat);
}

static void triple(const U32 *v) {
    number(v[0]); add(L"/"); number(v[1]); add(L"/"); number(v[2]);
}

static void format_status(void) {
    const Summary *s=&app.summary;
    const ServiceReport *r=s->reports;
    if (app.exit_code==10 || app.exit_code==11) {
        add(app.missing_export ? L"Missing QMI function." : L"Cannot load qccium8960.dll.");
        add(L"\nWindows error "); number(app.loader_error);
        add(L"\nModem capability is unknown.");
    } else if (!s->opened) {
        add(L"Services "); number(s->listed); add(L"/6");
        add(L"\nLookup DMS/IMS/IMSA ");
        error_code(r[DMS].lookup); add(L"/"); error_code(r[IMS].lookup);
        add(L"/"); error_code(r[IMSA].lookup);
        if (s->first_open_error) { add(L"\nOpen "); error_code(s->first_open_error); }
    } else {
        add(L"LTE "); number(s->lte); add(L"   V/I/D ");
        number(s->lte_voice); add(L"/"); number(s->lte_ims); add(L"/"); number(s->lte_domain);
        add(L"   SMS "); number(s->lte_sms);
        add(L"\nNAS "); outcomes(r[NAS].routes[0].reads,3);
        add(L"   Svc "); number(s->service_pref);
        add(L"\nVoice D/T/TD "); outcomes(&r[VOICE].routes[0].reads[1],3);
        add(L"\nPref "); triple(s->preference); add(L"   T field "); triple(s->tty_field);
        add(L"\nWDS "); outcomes(&r[WDS].routes[0].reads[1],2);
        add(L"   Link "); number(s->packet_status);
        add(L"\nAPN=ims "); number(s->apn_ims); add(L"   PCO "); number(s->pco);
        add(L"   IM "); number(s->im_cn);
        add(L"\nP-CSCF v4/v6 "); number(s->proxies4); add(L"/"); number(s->proxies6);
        add(L"\nIMS "); ims_row(&r[IMS],0,4);
        add(L"\nIMSA "); ims_row(&r[IMSA],0,2);
        add(L"   P/M "); outcomes(&r[IMS].routes[0].reads[5],2);
        values(&r[IMS].routes[0],&r[IMSA].routes[0]);
        add(L"\nClose for details");
        return;
    }
    add(L"\nExit "); number(app.exit_code);
    if (app.saved) {
        add(app.used_temp? L"   Temp" : L"   LocalState");
        add(L"\n"); add(app.filename);
    } else { add(L"   No log. File error "); number(app.file_error); }
}

static void caps(const ServiceReport *r,U32 index) {
    outcomes(&r[IMS].routes[index].reads[4],1);
    add(L"/"); outcomes(&r[IMSA].routes[index].reads[2],1);
}

static void format_details(void) {
    const Summary *s=&app.summary;
    const ServiceReport *r=s->reports;
    used=0;
    add(L"DMS "); outcomes(r[DMS].routes[0].reads,1);
    add(L"   Caps V/W "); outcomes(r[VOICE].routes[0].reads,1);
    add(L"/"); outcomes(r[WDS].routes[0].reads,1);
    add(L"\nRAT "); number(s->rat); add(L"   V/S "); number(s->prefer_voice);
    add(L"/"); number(s->prefer_sms);
    add(L"\nCaps I/A "); caps(r,0);
    if (r[IMS].opened>1 || r[IMSA].opened>1) {
        add(L" | "); caps(r,1);
        add(L"\nAlt IMS "); ims_row(&r[IMS],1,4);
        add(L"\nAlt IMSA "); ims_row(&r[IMSA],1,2);
        add(L"\nAlt P/M "); outcomes(&r[IMS].routes[1].reads[5],2);
        values(&r[IMS].routes[1],&r[IMSA].routes[1]);
    }
    add(L"\nEndpoints ");
    for (U32 g=0; g<=IMSA; ++g) {
        if (g) add(L"/");
        number(r[g].found);
    }
    if (s->first_open_error) { add(L"\nOpen "); error_code(s->first_open_error); }
    if (s->release_error) { add(L"\nRelease "); error_code(s->release_error); }
    if (app.previous.present) { add(L"\n0.1 N/V/W "); outcomes(app.previous.controls,3); }
    add(L"\nGETs OK "); number(s->successes); add(L"   Replies "); number(s->replies);
    add(L"\nExit "); number(app.exit_code);
    if (app.saved) {
        add(app.used_temp? L"   Temp" : L"   LocalState");
        add(L"\n"); add(app.filename);
    } else { add(L"   No log. File error "); number(app.file_error); }
}

#endif
#endif

static HR show(Obj *dispatcher, const Wide *caption) {
    Obj *dialogs=0,*dialog=0,*operation=0,*info=0;
    Handle text=0,title=0;
    HR rc=factory(L"Windows.UI.Popups.MessageDialog",&dialog_iid,&dialogs);
    if (!FAIL(rc)) rc=string(message,&text);
    if (!FAIL(rc)) rc=string(caption,&title);
    if (!FAIL(rc)) rc=CALL(dialogs,7,text,title,&dialog);
    if (!FAIL(rc)) rc=CALL(dialog,15,&operation);
    if (!FAIL(rc)) rc=CALL(operation,0,&info_iid,&info);
    U32 status=0;
    while (!FAIL(rc) && status==0) {
        rc=CALL(dispatcher,7,3); /* ProcessAllIfPresent */
        if (!FAIL(rc)) rc=CALL(info,7,&status);
        if (!status) Sleep(33);
    }
    DROP(info); DROP(operation); DROP(dialog); DROP(dialogs);
    WindowsDeleteString(title); WindowsDeleteString(text);
    return rc;
}

#if STATUS_PROBE >= 17 && STATUS_PROBE <= 41
#if STATUS_PROBE == 39
#include "saved_ui.h"
#endif
/* Cancel is the default and the Back action for confirmation dialogs.
 * Verify the exact affirmative command returned by a completed dialog. */
#if STATUS_PROBE >= 36
static int choose(Obj *dispatcher,int confirm) {
#elif STATUS_PROBE == 35
/* Switching apps can dismiss a dialog. Only Results should end a watch
 * early. Closing a dialog or selecting Wait leaves the timeout intact. */
static int choose(Obj *dispatcher,int watching) {
#else
static int offer(Obj *dispatcher) {
#endif
    static const Guid factory_iid={0xa21a8189,0x26b0,0x4676,{0xae,0x94,0x54,0x04,0x1b,0xc1,0x25,0xe8}};
    Obj *dialogs=0,*dialog=0,*commands=0,*make=0,*cancel=0,*start=0;
    Obj *operation=0,*info=0,*choice=0,*expected=0,*picked=0;
    Handle text=0,title=0,no=0,yes=0;
    HR rc=factory(L"Windows.UI.Popups.MessageDialog",&dialog_iid,&dialogs);
#if STATUS_PROBE >= 40
    const Wide *caption=
#if STATUS_PROBE == 41
        confirm==TRY_ONCE ? L"Confirm IMS change" :
#endif
        confirm==RESTORE ? L"Restore IMS setting" :
        (confirm ? L"Confirm registration" : L"IMS check " IMS_TITLE_VERSION);
    if (!FAIL(rc)) {
        prompt_ims(confirm);
        rc=string(message,&text);
        used=0; message[0]=0;
    }
#elif STATUS_PROBE >= 36
#if STATUS_PROBE == 39
    const Wide *caption=confirm==2 ? L"Last test" :
        (confirm ? L"Confirm IP call" : L"IP call " LTE_VERSION);
#else
    const Wide *caption=confirm ? L"Confirm one call" : L"LTE call " LTE_VERSION;
#endif
#if STATUS_PROBE == 36
    if (!FAIL(rc) && !confirm)
        rc=string(L"Spare 925 on SG home LTE. Choose your own second mobile. "
            L"The next screen asks before calling. Normal charges may apply. "
            L"No profile changes. Keep both phones ready.",&text);
    if (!FAIL(rc) && confirm) {
        add(L"Call ");
        for (U32 i=0;i<11;++i) {
            if (i==3 || i==7) add(L" ");
            message[used++]=(Wide)app.trial.number[i];
        }
        add(L"?\nOnly your own phone. Charges possible. Direct modem call. "
            L"Phone UI may be absent. Hang-up after 15 s may fail. Keep open. "
            L"End on the second phone if needed.");
#else
#if STATUS_PROBE >= 38
    if (!FAIL(rc) && !confirm)
        rc=string(L"Keypad unavailable. Choose your own second phone in People. "
            L"Use + and the country code when roaming. You will confirm before calling.",&text);
#else
    if (!FAIL(rc) && !confirm)
        rc=string(L"Use the 925 on SG home LTE. Choose your own second phone. "
            L"For international calls save one number with + and the country code. "
            L"Check charges. You will confirm before calling.",&text);
#endif
#if STATUS_PROBE == 39
    if (!FAIL(rc) && confirm==2) {
        last_call();
        rc=string(message,&text);
        message[0]=0; used=0;
    }
    if (!FAIL(rc) && confirm==1) {
#else
    if (!FAIL(rc) && confirm) {
#endif
        add(L"Call ");
        for (U32 i=0;i<MAX_DEST && app.trial.number[i];++i)
            message[used++]=(Wide)app.trial.number[i];
        add(L"?\n");
        if (app.trial.number[0]!='+') add(L"No country code added. ");
#if STATUS_PROBE >= 38
#if STATUS_PROBE == 39
        add(L"Only your own phone. Roaming and international rates may apply. "
            L"One IP voice request. Hang-up after 15 s may fail. Check both phones. "
            L"Reopen for saved results.");
#else
        add(L"Only your own phone. Roaming and international rates may apply. "
            L"Direct modem call. Phone UI may be absent. Hang-up after 15 s may fail. "
            L"Keep open. End on the other phone if needed.");
#endif
#else
        add(L"Only your own phone. Direct modem call. International rates may apply. "
            L"Phone UI may be absent. Hang-up after 15 s may fail. "
            L"Keep open. End on the second phone if needed.");
#endif
#endif
        rc=string(message,&text);
        for (U32 i=0;i<used;++i) ((volatile Wide *)message)[i]=0;
        used=0;
    }
#elif STATUS_PROBE == 35
    const Wide *caption=watching ? L"Ready - 45 seconds" : L"Call watch 0.35";
    if (!FAIL(rc)) rc=string(watching ?
        L"Hold Back and switch to Phone. Call your own second phone once. Return promptly "
        L"and tap Results after the attempt. Wait hides this message. Hang up in Phone." :
        L"Observe an outgoing call for up to 45 seconds. No dialing or profile changes. "
        L"No numbers saved. Prepare your own test number in Phone first. "
        L"Normal call charges may apply. Start and wait for Ready.",&text);
#elif STATUS_PROBE == 34
    const Wide *caption=L"Live IMS data 0.34";
    if (!FAIL(rc)) rc=string(L"Spare RM-892 on home LTE only. Start adds modem and Windows profiles, "
        L"requests one ims data session and tries to remove them. Charges, service loss "
        L"and leftover profiles are possible. No calls. Keep open until done.",&text);
#elif STATUS_PROBE == 33
    const Wide *caption=L"Local socket check 0.33";
    if (!FAIL(rc)) rc=string(L"RM-892 on LTE with Wi-Fi off. Reads link status and tests temporary "
        L"UDP ports on P1 and all local addresses. No packets sent, profile changes, "
        L"connection requests or calls. Reports counts and status only.",&text);
#elif STATUS_PROBE == 32
    const Wide *caption=L"Local path check 0.32";
    if (!FAIL(rc)) rc=string(L"RM-892 on LTE with Wi-Fi off. Start reads modem and Windows link "
        L"status and tests local UDP sockets. No packets sent, profile changes, connection "
        L"requests or calls. Only counts and status are reported.",&text);
#elif STATUS_PROBE == 31
    const Wide *caption=L"Two IMS profiles 0.31";
    if (!FAIL(rc)) rc=string(L"Spare RM-892 on home LTE only. Start requests two temporary modem profiles "
        L"for ims, checks both and tries to remove them. No connection or call. "
        L"Data may drop. Failure or interruption may leave profiles. Keep open until results.",&text);
#elif STATUS_PROBE == 30
    const Wide *caption=L"Temporary profile 0.30";
    if (!FAIL(rc)) rc=string(L"Spare RM-892 on home LTE only. Start requests one temporary modem profile "
        L"with a dummy APN, checks its label and tries to remove it. No connection or call. "
        L"Data may drop. Failure or interruption may leave a profile. Keep open until results.",&text);
#elif STATUS_PROBE == 29
    const Wide *caption=L"Read-only check 0.29";
    if (!FAIL(rc)) rc=string(L"RM-892 test phone on LTE. Start reads link status and profile lists, "
        L"then checks up to 16 secondary profiles. Only counts and status are reported. "
        L"No profile edits, connections or calls. Keep open until results.",&text);
#elif STATUS_PROBE >= 24
#if STATUS_PROBE == 28
    const Wide *caption=L"Live IMS test 0.28";
#elif STATUS_PROBE == 27
    const Wide *caption=L"Live IMS test 0.27";
#elif STATUS_PROBE == 26
    const Wide *caption=L"Live IMS test 0.26";
#elif STATUS_PROBE == 25
    const Wide *caption=L"Live IMS test 0.25";
#else
    const Wide *caption=L"Live IMS test 0.24";
#endif
    if (!FAIL(rc)) rc=string(L"RM-892 test phone, home LTE only. Start creates a temporary modem profile, "
#if STATUS_PROBE == 28
        L"checks its IPv4-only type, requests one ims IPv4 connection and compares addresses "
        L"and IMS status. It then tries to close it and remove the profile. "
#elif STATUS_PROBE == 27
        L"opens one ims IPv4 connection, compares local addresses and reads IMS status over several "
        L"seconds, then tries to close it and remove the profile. "
#elif STATUS_PROBE == 26
        L"requests one ims IPv4 connection, then tries to close it and remove the profile. "
#else
        L"requests one ims IPv6 connection, then tries to close it and remove the profile. "
#endif
        L"Data may drop or cost money. Cleanup can fail. Keep open and unlocked until results.",&text);
#elif STATUS_PROBE == 23
    const Wide *caption=L"Active link comparison 0.23";
    if (!FAIL(rc)) rc=string(L"Check four modem channels and compare IMS and SMS status on active and idle links. "
        L"Only numeric results and proxy counts are saved locally. "
        L"No settings changes, calls, messages or connections.",&text);
#elif STATUS_PROBE == 22
    const Wide *caption=L"Cellular links 0.22";
    if (!FAIL(rc)) rc=string(L"Count Windows cellular interfaces, layers and default routes. "
        L"Read link and profile status on four modem channels. "
        L"No connection or settings changes. Only numeric results are saved locally.",&text);
#elif STATUS_PROBE == 21
    const Wide *caption=L"Cellular links 0.21";
    if (!FAIL(rc)) rc=string(L"Count Windows cellular interfaces and default routes. "
        L"Read link and profile status on four modem channels. "
        L"No connection or settings changes. Only numeric results are saved locally.",&text);
#elif STATUS_PROBE == 20
    const Wide *caption=L"Profile check 0.20";
    if (!FAIL(rc)) rc=string(L"Compare the broadband driver and read up to eight listed 3GPP profiles. "
        L"Only categories and numeric results are saved locally. "
        L"No changes or data connections. Keep open until results.",&text);
#elif STATUS_PROBE == 19
    const Wide *caption=L"IMS notification test 0.19";
    if (!FAIL(rc)) rc=string(L"Idle test phone only.\n"
        L"Read IMS status and briefly request notifications for two app clients. "
        L"No calls, registration attempt or settings changes. Keep open until results.",&text);
#elif STATUS_PROBE == 18
    const Wide *caption=L"IMS service test 0.18";
    if (!FAIL(rc)) rc=string(L"Idle test phone only.\n"
        L"Check IMS status and briefly advertise data and media services. "
        L"An unanswered request may time out or retry. No calls or data setup. "
        L"Keep open until results.",&text);
#else
    const Wide *caption=L"IMS data test 0.17";
    if (!FAIL(rc)) rc=string(L"Use only on an idle test phone.\n"
        L"Advertise an IMS data service for an 8 second test. A modem request "
        L"may time out or retry. No reply or call will be sent. Keep the app open.",&text);
#endif
    if (!FAIL(rc)) rc=string(caption,&title);
    if (!FAIL(rc)) rc=CALL(dialogs,7,text,title,&dialog);
    if (!FAIL(rc)) rc=factory(L"Windows.UI.Popups.UICommand",&factory_iid,&make);
#if STATUS_PROBE >= 40
    if (!FAIL(rc)) rc=string(confirm ? L"Cancel" : L"Close",&no);
    if (!FAIL(rc)) rc=string(
#if STATUS_PROBE == 41
        confirm==TRY_ONCE ? L"Try once" :
#endif
        confirm==RESTORE ? L"Restore" : (confirm ? L"Register" : L"Check"),&yes);
#elif STATUS_PROBE >= 36
#if STATUS_PROBE == 39
    if (!FAIL(rc)) rc=string(confirm==2 ? L"Close" : L"Cancel",&no);
    if (!FAIL(rc)) rc=string(confirm==2 ? L"Keypad" : (confirm ? L"Call" : L"Choose"),&yes);
#else
    if (!FAIL(rc)) rc=string(L"Cancel",&no);
    if (!FAIL(rc)) rc=string(confirm ? L"Call" : L"Choose",&yes);
#endif
#elif STATUS_PROBE == 35
    if (!FAIL(rc)) rc=string(watching ? L"Wait" : L"Cancel",&no);
    if (!FAIL(rc)) rc=string(watching ? L"Results" : L"Start",&yes);
#else
    if (!FAIL(rc)) rc=string(L"Cancel",&no);
    if (!FAIL(rc)) rc=string(L"Start",&yes);
#endif
    if (!FAIL(rc)) rc=CALL(make,6,no,&cancel);
    if (!FAIL(rc)) rc=CALL(make,6,yes,&start);
    if (!FAIL(rc)) rc=CALL(dialog,8,&commands);
    if (!FAIL(rc)) rc=CALL(commands,13,cancel);
    if (!FAIL(rc)) rc=CALL(commands,13,start);
    if (!FAIL(rc)) rc=CALL(dialog,10,0);
    if (!FAIL(rc)) rc=CALL(dialog,12,0);
    if (!FAIL(rc)) rc=CALL(dialog,15,&operation);
    if (!FAIL(rc)) rc=CALL(operation,0,&info_iid,&info);
    U32 status=0;
    while (!FAIL(rc) && status==0) {
        rc=CALL(dispatcher,7,3);
        if (!FAIL(rc)) rc=CALL(info,7,&status);
        if (!status) Sleep(33);
    }
    if (!FAIL(rc) && status==1) rc=CALL(operation,8,&choice);
    if (!FAIL(rc) && choice) rc=CALL(choice,0,&unknown_iid,&picked);
    if (!FAIL(rc) && picked) rc=CALL(start,0,&unknown_iid,&expected);
    int approved=!FAIL(rc) && picked && picked==expected;
    DROP(picked); DROP(expected); DROP(choice); DROP(info); DROP(operation);
    DROP(commands); DROP(cancel); DROP(start); DROP(make); DROP(dialog); DROP(dialogs);
    WindowsDeleteString(yes); WindowsDeleteString(no);
    WindowsDeleteString(title); WindowsDeleteString(text);
#if STATUS_PROBE == 35
    if (watching) return approved;
#endif
    if (FAIL(rc)) {
        add(L"Dialog failed. No test run.");
        show(dispatcher,caption);
    }
    return approved;
}
#if STATUS_PROBE >= 36 && STATUS_PROBE <= 39
#include "trial_ui.h"
#elif STATUS_PROBE == 35
static int offer(Obj *dispatcher) { return choose(dispatcher,0); }
#endif
#endif

static int same(const Guid *a,const Guid *b) {
    const Byte *x=(const Byte *)a,*y=(const Byte *)b;
    for (U32 i=0;i<sizeof(Guid);++i) if (x[i]!=y[i]) return 0;
    return 1;
}

/* The two framework objects are singletons with process lifetime. */
static HR qi(Obj *o,const Guid *id,Obj **out) {
    *out=0;
    if (same(id,o->iid)||same(id,&unknown_iid)||same(id,&inspect_iid)||same(id,&agile_iid)) {
        *out=o; return 0;
    }
    return (HR)0x80004002;
}
static U32 retain(Obj *o) { (void)o; return 2; }
static U32 release(Obj *o) { (void)o; return 1; }
static HR iids(Obj *o,U32 *n,Guid **p) { (void)o; *n=0; *p=0; return 0; }
static HR class_name(Obj *o, Handle *h) { (void)o; return string(L"LumiaQmiProbe.App",h); }
static HR trust(Obj *o, U32 *n) { (void)o; *n=0; return 0; }
static HR noop(Obj *o, Handle p) { (void)o; (void)p; return 0; }
static HR set_window(Obj *o, Obj *w) {
    (void)o; CALL(w,1); DROP(window); window=w; return 0;
}
static HR run_view(Obj *o) {
    (void)o;
    Obj *dispatcher=0;
    if (!window) return (HR)0x80004005;
    HR rc=CALL(window,9,&dispatcher);
    if (FAIL(rc)) return rc;
    rc=CALL(window,18); /* Activate the UI before starting a worker. */
    if (!FAIL(rc)) rc=CALL(dispatcher,7,3);
    if (!FAIL(rc)) {
#if STATUS_PROBE >= 40
        if (!choose(dispatcher,INSPECT)) { DROP(dispatcher); return 0; }
        local_folder();
        for (U32 phase=0; phase<2; ++phase) {
            if (!pump(dispatcher)) break;
            Handle w=CreateThread(0,0,run_probe,&app,0,0);
            if (!w) { add(L"Worker error "); number(GetLastError()); }
            else {
                U32 wait;
                do {
                    wait=WaitForSingleObject(w,0);
                    if (wait==258) {
                        if (FAIL(CALL(dispatcher,7,3)) || !foreground())
                            __atomic_store_n(&app.ims.hidden,1u,__ATOMIC_RELEASE);
                        Sleep(33);
                    }
                } while (wait==258);
                CloseHandle(w);
                if (wait) add(L"Worker result unknown.");
                else if (!phase && app.ims.offer && app.exit_code<10 && app.saved &&
                         !app.file_error && !app.ims.hidden) {
                    if (!pump(dispatcher)) break;
                    if (choose(dispatcher,app.ims.offer)) {
                        app.ims.stamp=GetTickCount();
                        app.ims.approved=app.ims.offer;
                        continue;
                    }
                    app.ims.gate=L"cancelled";
                    format_status();
                } else format_status();
            }
            if (pump(dispatcher)) rc=show(dispatcher,L"Lumia QMI Probe " IMS_TITLE_VERSION);
            break;
        }
#else
#if STATUS_PROBE >= 17 && STATUS_PROBE <= 39
#if STATUS_PROBE == 39
        local_folder();
        previous_report(&app);
        if (!choose(dispatcher,2)) { DROP(dispatcher); return 0; }
#endif
        if (!offer(dispatcher)) { DROP(dispatcher); return 0; }
#endif
#if STATUS_PROBE != 39
        local_folder();
#endif
#if STATUS_PROBE >= 36
        EndBox box={0};
        if (FAIL(arm_end(dispatcher,&box))) {
            wipe_number(&app.trial);
            close_end(dispatcher,&box);
            add(L"No call. End control unavailable.");
            rc=show(dispatcher,L"LTE test " LTE_VERSION);
            DROP(dispatcher); return rc;
        }
#endif
        Handle worker=CreateThread(0,0,run_probe,&app,0,0);
        if (!worker) { add(L"Worker error "); number(GetLastError()); }
        else {
            U32 wait;
#if STATUS_PROBE == 35
            U32 shown=0;
#endif
            do {
                wait=WaitForSingleObject(worker,0);
#if STATUS_PROBE >= 36
                if (wait==258) check_end(dispatcher,&box);
#elif STATUS_PROBE == 35
                if (wait==258 && !shown && __atomic_load_n(&app.watch.ready,__ATOMIC_ACQUIRE)) {
                    shown=1;
                    if (choose(dispatcher,1))
                        __atomic_store_n(&app.watch.finish,1u,__ATOMIC_RELEASE);
                }
#endif
                if (wait==258) { CALL(dispatcher,7,3); Sleep(33); }
            } while (wait==258);
            if (wait==0) format_status(); else add(L"Cannot observe worker.");
            CloseHandle(worker);
        }
#if STATUS_PROBE >= 36
        if (!worker) wipe_number(&app.trial);
        close_end(dispatcher,&box);
#if STATUS_PROBE >= 38
#if STATUS_PROBE == 39
        if (settle(dispatcher,6))
            rc=show(dispatcher,L"Lumia QMI Probe " LTE_VERSION);
#else
        settle(dispatcher,6);
        rc=show(dispatcher,L"Lumia QMI Probe " LTE_VERSION);
#endif
#else
        rc=show(dispatcher,L"Lumia QMI Probe " LTE_VERSION);
#endif
#elif STATUS_PROBE == 35
        rc=show(dispatcher,L"Lumia QMI Probe 0.35");
#elif STATUS_PROBE == 34
        rc=show(dispatcher,L"Lumia QMI Probe 0.34");
#elif STATUS_PROBE == 33
        rc=show(dispatcher,L"Lumia QMI Probe 0.33");
#elif STATUS_PROBE == 32
        rc=show(dispatcher,L"Lumia QMI Probe 0.32");
#elif STATUS_PROBE == 31
        rc=show(dispatcher,L"Lumia QMI Probe 0.31");
#elif STATUS_PROBE == 30
        rc=show(dispatcher,L"Lumia QMI Probe 0.30");
#elif STATUS_PROBE == 29
        rc=show(dispatcher,L"Lumia QMI Probe 0.29");
#elif STATUS_PROBE == 28
        rc=show(dispatcher,L"Lumia QMI Probe 0.28");
#elif STATUS_PROBE == 27
        rc=show(dispatcher,L"Lumia QMI Probe 0.27");
#elif STATUS_PROBE == 26
        rc=show(dispatcher,L"Lumia QMI Probe 0.26");
#elif STATUS_PROBE == 25
        rc=show(dispatcher,L"Lumia QMI Probe 0.25");
#elif STATUS_PROBE == 24
        rc=show(dispatcher,L"Lumia QMI Probe 0.24");
#elif STATUS_PROBE == 23
        rc=show(dispatcher,L"Lumia QMI Probe 0.23");
#elif STATUS_PROBE == 22
        rc=show(dispatcher,L"Lumia QMI Probe 0.22");
#elif STATUS_PROBE == 21
        rc=show(dispatcher,L"Lumia QMI Probe 0.21");
#elif STATUS_PROBE == 20
        rc=show(dispatcher,L"Lumia QMI Probe 0.20");
#elif STATUS_PROBE == 19
        rc=show(dispatcher,L"Lumia QMI Probe 0.19");
#elif STATUS_PROBE == 18
        rc=show(dispatcher,L"Lumia QMI Probe 0.18");
#elif STATUS_PROBE == 17
        rc=show(dispatcher,L"Lumia QMI Probe 0.17");
#elif STATUS_PROBE == 16
        rc=show(dispatcher,L"Lumia QMI Probe 0.16");
#elif STATUS_PROBE == 15
        rc=show(dispatcher,L"Lumia QMI Probe 0.15");
#elif STATUS_PROBE == 14
        rc=show(dispatcher,L"Lumia QMI Probe 0.14");
#elif STATUS_PROBE == 13
        rc=show(dispatcher,L"Lumia QMI Probe 0.13");
#elif STATUS_PROBE == 12
        rc=show(dispatcher,L"Lumia QMI Probe 0.12");
#elif STATUS_PROBE == 11
        rc=show(dispatcher,L"Lumia QMI Probe 0.11");
#elif STATUS_PROBE == 10
        rc=show(dispatcher,L"Lumia QMI Probe 0.10");
#elif STATUS_PROBE == 9
        rc=show(dispatcher,L"Lumia QMI Probe 0.9");
#elif STATUS_PROBE == 8
        rc=show(dispatcher,L"Lumia QMI Probe 0.8");
#elif STATUS_PROBE == 7
        rc=show(dispatcher,L"Lumia QMI Probe 0.7");
#elif STATUS_PROBE == 6
        rc=show(dispatcher,L"Lumia QMI Probe 0.6");
#elif STATUS_PROBE == 5
        rc=show(dispatcher,L"Lumia QMI Probe 0.5");
#elif STATUS_PROBE == 4
        rc=show(dispatcher,L"Lumia QMI Probe 0.4");
#else
        rc=show(dispatcher,L"Lumia QMI Probe 0.3");
        if (!FAIL(rc) && app.summary.opened) {
            format_details();
            CALL(dispatcher,7,3);
            rc=show(dispatcher,L"QMI details");
        }
#endif
#endif
    }
    DROP(dispatcher);
    return rc;
}
static HR stop_view(Obj *o) { (void)o; DROP(window); window=0; return 0; }
static void *view_methods[]={qi,retain,release,iids,class_name,trust,noop,set_window,noop,run_view,stop_view};
static Obj view={view_methods,&view_iid};
static HR create_view(Obj *o, Obj **out) { (void)o; *out=&view; return 0; }
static void *source_methods[]={qi,retain,release,iids,class_name,trust,create_view};
static Obj source={source_methods,&source_iid};

void start(void) {
    Obj *core=0;
    HR rc=RoInitialize(1); /* RO_INIT_MULTITHREADED */
    if (!FAIL(rc)) {
        rc=factory(L"Windows.ApplicationModel.Core.CoreApplication",&core_iid,&core);
        if (!FAIL(rc)) rc=CALL(core,13,&source);
        DROP(core);
        RoUninitialize();
    }
    if (FAIL(rc)) OutputDebugStringA("LumiaQmiProbe: WinRT activation or UI failed.\r\n");
    ExitProcess(FAIL(rc)?(U32)rc:app.exit_code);
}
