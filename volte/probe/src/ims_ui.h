#ifndef LUMIA_IMS_UI_H
#define LUMIA_IMS_UI_H

static int foreground(void) {
    Byte yes=0;
    return window && !FAIL(CALL(window,17,&yes)) && yes;
}
static int pump(Obj *dispatcher) {
    for (U32 i=0;i<6;++i) {
        Sleep(33);
        if (FAIL(CALL(dispatcher,7,3)) || !foreground()) return 0;
    }
    return 1;
}
static void ims_status(const ImsStatus *s) {
    if (ims_voice(s)) add(L"IMS + cell voice");
    else if (ims_active(s)) add(L"IMS registered");
    else if (s->state==1) add(L"Registering");
    else if (s->state==3) add(L"Limited IMS");
    else if (s->state==0 || s->registered==0) add(L"Unregistered");
    else add(L"IMS unknown");
}
static void mode_value(const ImsStatus *s) {
    if (s->windows<=1) { add(L"W"); number(s->windows); }
    else if (s->windows==DM_FAILURE) add(L"Q3/F");
    else if (s->windows==DM_INVALID) add(L"Q3/?");
    else if (s->manager.state==ACCEPTED) number(s->mode);
    else outcomes(&s->manager,1);
}
static void format_status(void) {
    const Registration *r=&app.ims;
    const ImsStatus *a=&r->before,*b=r->approved ? &r->after : a;
    if (r->approved && !r->attempted) a=b;
    if (app.exit_code==10 || app.exit_code==11) {
        add(L"QMI unavailable "); number(app.loader_error); return;
    }
    ims_status(b); add(L"  Exit "); number(app.exit_code);
    add(L"\nGate "); add(r->gate ? r->gate : L"-");
#if STATUS_PROBE == 41
    if (r->attempted && r->approved==TRY_ONCE) add(L"  Prior ?");
#endif
    add(L"\nTest "); mode_value(a);
    if (r->attempted) { add(L" to "); mode_value(b); }
    add(L"  R"); number(r->roaming);
    if (r->attempted) {
#if STATUS_PROBE == 41
        add(r->approved==RESTORE ? L"\nSet 1 " : L"\nSet 0 ");
#else
        add(r->approved==REGISTER ? L"\nSet 0 " : L"\nSet 1 ");
#endif
        outcomes(&r->change,1);
        if (r->change.has_detail) { add(L" X"); number(r->change.detail); }
        add(L"  "); number(r->write_ms); add(L"ms");
    } else {
        add(L"\nNo set  LTE "); outcomes(&r->attach,1);
        add(L"  Calls "); outcomes(&r->idle,1);
    }
    add(L"\nIMSA "); outcomes(&a->registration,1); add(L"/"); outcomes(&a->service,1);
    if (r->attempted) {
        add(L"\nAfter "); outcomes(&b->registration,1); add(L"/"); outcomes(&b->service,1);
    }
    add(L"\nReg "); number(b->registered); add(L"/"); number(b->state);
    add(L"  Err "); number(r->last_error!=UNKNOWN ? r->last_error : b->failure);
    add(L"\nVoice "); number(b->voice); add(L"  RAT "); number(b->rat);
    add(L"\nDomain "); number(a->domain);
    if (r->attempted) { add(L" to "); number(b->domain); }
    add(L"  IMS "); number(b->support);
    if (r->attempted) {
        add(L"\nReads "); number(r->checks);
        add(L"  Seen "); number(r->saw_reg); add(L"/"); number(r->saw_voice);
        add(L"  "); number(r->elapsed); add(L"ms");
    }
    add(L"\nRel "); number(r->released); add(L"/"); number(r->opened);
    if (r->attempted && app.exit_code==4) add(L"  Check only");
}
static void prompt_ims(U32 action) {
    const ImsStatus *s=&app.ims.before;
    if (!action) {
        add(L"Use an idle Lumia 925 on LTE.\n"
            L"Check reads IMS and voice status. "
            L"Nothing changes without a second confirmation. "
            L"No call or text.");
        return;
    }
#if STATUS_PROBE == 41
    if (action==TRY_ONCE) {
        add(L"Turn IMS test mode off once?\n"
            L"Original value unknown.\n"
            L"No verified undo.\n"
            L"May persist after reboot and affect calls or SMS. "
            L"Roaming charges may apply.\n"
            L"Keep open for about 30 s.");
        return;
    }
#endif
    ims_status(s);
    add(L"\nTest mode "); mode_value(s); add(L"  R"); number(app.ims.roaming);
    if (action==RESTORE) {
        add(L"\nRestore test mode 1?\n"
            L"This can stop IMS, including voice and SMS. "
            L"Only on the same test phone and SIM. May persist after reboot.");
    } else {
        add(L"\nTurn IMS test mode off once?\n"
            L"May persist after reboot and affect calls or SMS. "
            L"Roaming charges may apply.");
    }
    add(L"\nKeep open for about 30 s.");
}
#endif
