#ifndef LUMIA_SAVED_UI_H
#define LUMIA_SAVED_UI_H
/* Never use retained text as dialog content. Missing fields stay unknown. */
static void last_call(void) {
    const CallRecord *r=&app.last;
    const U32 *v=r->field;
    used=0;
    if (!r->version) {
        add(L"No saved 0.38 or 0.39 call.\nThe previous run may have\nstopped before saving.\n\n"
            L"Close to exit.\nKeypad starts a new test.\nNo automatic redial.");
        return;
    }
    add(L"Probe 0."); number(r->version);
    add(r->complete ? L"  Exit " : L"  Partial  Exit "); number(v[REC_EXIT]);
    if (!r->complete || v[REC_CHECK]==1) add(L"\nCheck both phones.");
    add(L"\nDial ");
    if (v[REC_DIAL]==ACCEPTED) add(L"accepted");
    else if (v[REC_DIAL]==REJECTED) {
        add(L"rejected");
        if (v[REC_QMI]!=UNKNOWN) { add(L" Q"); number(v[REC_QMI]); }
    } else if (v[REC_DIAL]==TRANSPORT) add(L"transport error");
    else if (v[REC_DIAL]==MALFORMED) add(L"unconfirmed");
    else if (!v[REC_REQUESTED]) add(L"skipped");
    else if (v[REC_ARMED]==1) add(L"prepared, reply ?");
    else add(L"unknown");
    if (r->version==38) {
        add(L"\nRequested "); number(v[REC_REQUESTED]);
        if (r->complete && !v[REC_EXIT]) add(L"\nIP+LTE talk seen");
        if (r->complete && v[REC_EXIT]==3) add(L"\nNo IP+LTE talk seen");
        add(L"\n0.38 saved no reasons.");
    } else {
        add(L"\nms "); number(v[REC_MS]); add(L"  Why "); number(v[REC_WHY]);
        add(L"\nSetup "); number(v[REC_SETUP]); add(L"  Alert "); number(v[REC_ALERT]);
        add(L"\nState/T/M "); number(v[REC_STATE]); add(L"/");
        number(v[REC_KIND]); add(L"/"); number(v[REC_MODE]);
        add(L"\nIP+LTE "); number(v[REC_IP]); add(L"  Talk "); number(v[REC_TALK]);
        add(L"\nEnd "); number(v[REC_END]); add(L"  Why "); number(v[REC_REASON]);
        add(L"\nStop ");
        if (v[REC_STOP]==1) add(L"UI");
        else if (v[REC_STOP]==2) add(L"timer");
        else number(v[REC_STOP]);
        add(L"  Hidden "); number(v[REC_HIDE]);
        add(L"\nTime "); number(v[REC_ELAPSED]); add(L"  Gap "); number(v[REC_GAP]);
    }
    add(L"\nIdle "); number(v[REC_EMPTY]); add(L"  Check "); number(v[REC_CHECK]);
}
#endif
