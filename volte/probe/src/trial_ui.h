#ifndef LUMIA_TRIAL_UI_H
#define LUMIA_TRIAL_UI_H
#if STATUS_PROBE >= 38
#include "pad_input.h"
#endif
/* WP8.1 WinRT ABI from the RM-892 Windows.winmd. Only the selected
 * phone value is requested. No address-book enumeration or clipboard. */
static HR pick_number(Obj *dispatcher,U32 *stage) {
    static const Guid activate={0x35,0,0,{0xc0,0,0,0,0,0,0,0x46}};
    static const Guid picker2={0xb35011cf,0x5cef,0x4d24,{0xaa,0x0c,0x34,0x0c,0x52,0x08,0x72,0x5d}};
    static const Guid contact2={0xf312f365,0xbb77,0x4c94,{0x80,0x2d,0x83,0x28,0xce,0xe4,0x0c,0x08}};
    static const Guid phone={0x467dab65,0x2712,0x4f52,{0xb7,0x83,0x9e,0xa8,0x11,0x1c,0x63,0xcd}};
    Obj *make=0,*obj=0,*picker=0,*fields=0,*op=0,*info=0,*contact=0;
    Obj *c=0,*phones=0,*item=0,*entry=0;
    Handle number_text=0;
    U32 status=0,count=0;
    *stage=1;
    HR rc=factory(L"Windows.ApplicationModel.Contacts.ContactPicker",&activate,&make);
    if (FAIL(rc) || !make) goto done;
    rc=CALL(make,6,&obj);
    if (FAIL(rc) || !obj) goto done;
    *stage=2;
    rc=CALL(obj,0,&picker2,&picker);
    if (FAIL(rc) || !picker) goto done;
    rc=CALL(picker,6,&fields);
    if (FAIL(rc) || !fields) goto done;
    rc=CALL(fields,13,1); /* ContactFieldType.PhoneNumber */
    if (FAIL(rc)) goto done;
    *stage=3;
    rc=CALL(picker,7,&op);
    if (FAIL(rc) || !op) goto done;
    rc=CALL(op,0,&info_iid,&info);
    if (FAIL(rc) || !info) goto done;
    while (!status) {
        rc=CALL(dispatcher,7,3);
        if (FAIL(rc)) goto done;
        rc=CALL(info,7,&status);
        if (FAIL(rc)) goto done;
        if (!status) Sleep(33);
    }
    if (status==2) { rc=1; goto done; }
    if (status!=1) {
        HR err=0;
        rc=CALL(info,8,&err);
        if (!FAIL(rc)) rc=FAIL(err) ? err : (HR)0x80004005;
        goto done;
    }
    rc=CALL(op,8,&contact);
    if (FAIL(rc)) goto done;
    if (!contact) { rc=1; goto done; }
    *stage=4;
    rc=CALL(contact,0,&contact2,&c);
    if (FAIL(rc) || !c) goto done;
    rc=CALL(c,10,&phones);
    if (FAIL(rc) || !phones) goto done;
    rc=CALL(phones,7,&count);
    if (FAIL(rc)) goto done;
    *stage=5;
    if (count!=1) { rc=(HR)0x80070057; goto done; }
    rc=CALL(phones,6,0,&item);
    if (FAIL(rc) || !item) goto done;
    rc=CALL(item,0,&phone,&entry);
    if (FAIL(rc) || !entry) goto done;
    rc=CALL(entry,6,&number_text);
    if (!FAIL(rc) && number_text) {
        U32 len=0;
        const Wide *raw=WindowsGetStringRawBuffer(number_text,&len);
        if (select_number(&app.trial,raw,len)) *stage=0;
        else rc=(HR)0x80070057;
    }
done:
    WindowsDeleteString(number_text);
    DROP(entry); DROP(item); DROP(phones); DROP(c); DROP(contact);
    DROP(info); DROP(op); DROP(fields); DROP(picker); DROP(obj); DROP(make);
    if (*stage && rc==0) rc=(HR)0x80004003;
    return rc;
}

static int offer(Obj *dispatcher) {
#if STATUS_PROBE >= 38
    U32 mode=enter_number(dispatcher);
    if (mode==PAD_CANCEL) return 0;
    /* Never open People as an automatic side effect of graphics failure. */
    if (mode==PAD_NONE && !choose(dispatcher,0)) return 0;
    U32 stage=0;
    HR rc=mode==PAD_REVIEW ? 0 : pick_number(dispatcher,&stage);
    if (!settle(dispatcher,mode==PAD_REVIEW ? 7 : 15)) {
        wipe_number(&app.trial);
        return 0;
    }
    if (rc==1) {
        add(L"No call. No number returned.\nUse the keypad.");
        show(dispatcher,L"LTE test " LTE_VERSION);
    }
#else
    if (!choose(dispatcher,0)) return 0;
    U32 stage=0;
    HR rc=pick_number(dispatcher,&stage);
#endif
    if (FAIL(rc)) {
        add(L"No call. Picker "); number(stage); add(L"\nError "); error_code(rc);
#if STATUS_PROBE == 36
        if (stage==5) add(L"\nSelect a single SG mobile\nnumber starting 8 or 9,\nexcluding 99.");
#else
        if (stage==5) add(L"\nChoose one number with\n7 to 15 digits. For calls\nabroad use + and country\ncode. No (0) or extensions.");
#endif
        show(dispatcher,L"LTE test " LTE_VERSION);
    }
    if (rc || stage || !choose(dispatcher,1)) {
        wipe_number(&app.trial);
        return 0;
    }
    app.trial.stamp=GetTickCount();
#if STATUS_PROBE >= 38
    /* After consent, losing the foreground cancels the pending request.
     * Time spent dismissing the dialog counts toward the five-second gate. */
    for (U32 i=0;i<5;++i) {
        Sleep(33);
        if (FAIL(CALL(dispatcher,7,3)) || !visible()) {
            wipe_number(&app.trial);
            return 0;
        }
    }
#endif
    app.trial.confirmed=1;
    return 1;
}

/* Present a real End command before any request. An error, cancellation,
 * Back or completion while the worker runs all request a stop. */
typedef struct { Obj *dialog,*op,*info; } EndBox;
static HR arm_end(Obj *dispatcher,EndBox *box) {
    static const Guid command={0xa21a8189,0x26b0,0x4676,{0xae,0x94,0x54,0x04,0x1b,0xc1,0x25,0xe8}};
    Obj *dialogs=0,*make=0,*item=0,*items=0;
    Handle body=0,title=0,label=0;
    HR rc=factory(L"Windows.UI.Popups.MessageDialog",&dialog_iid,&dialogs);
    if (!FAIL(rc)) rc=string(L"Keep this screen open. Tap End to request hang-up or show results. "
        L"Automatic hang-up can fail. Check your second phone and end the call there if needed.",&body);
    if (!FAIL(rc)) rc=string(L"LTE test - 15 s",&title);
    if (!FAIL(rc)) rc=CALL(dialogs,7,body,title,&box->dialog);
    if (!FAIL(rc)) rc=factory(L"Windows.UI.Popups.UICommand",&command,&make);
    if (!FAIL(rc)) rc=string(L"End",&label);
    if (!FAIL(rc)) rc=CALL(make,6,label,&item);
    if (!FAIL(rc)) rc=CALL(box->dialog,8,&items);
    if (!FAIL(rc)) rc=CALL(items,13,item);
    if (!FAIL(rc)) rc=CALL(box->dialog,10,0);
    if (!FAIL(rc)) rc=CALL(box->dialog,12,0);
    if (!FAIL(rc)) rc=CALL(box->dialog,15,&box->op);
    if (!FAIL(rc)) rc=CALL(box->op,0,&info_iid,&box->info);
    if (!FAIL(rc)) rc=CALL(dispatcher,7,3);
    U32 status=UNKNOWN;
    if (!FAIL(rc)) rc=CALL(box->info,7,&status);
#if STATUS_PROBE >= 38
    if (!FAIL(rc) && !visible()) rc=(HR)0x800704c7;
#endif
    DROP(items); DROP(item); DROP(make); DROP(dialogs);
    WindowsDeleteString(label); WindowsDeleteString(title); WindowsDeleteString(body);
    return !FAIL(rc) && status ? (HR)0x800704c7 : rc;
}
static void check_end(Obj *dispatcher,EndBox *box) {
    U32 status=UNKNOWN;
#if STATUS_PROBE == 39
    if (!visible()) __atomic_store_n(&app.trial.hidden,1u,__ATOMIC_RELEASE);
#endif
    if (FAIL(CALL(dispatcher,7,3)) || FAIL(CALL(box->info,7,&status)) || status)
        __atomic_store_n(&app.trial.watch.finish,1u,__ATOMIC_RELEASE);
}
static void close_end(Obj *dispatcher,EndBox *box) {
    U32 status=UNKNOWN;
    if (box->info && !FAIL(CALL(box->info,7,&status)) && !status) {
        CALL(box->info,9); /* Cancel only the status dialog after the worker returns. */
        while (!status && !FAIL(CALL(dispatcher,7,3)) &&
               !FAIL(CALL(box->info,7,&status))) if (!status) Sleep(33);
    }
    DROP(box->info); DROP(box->op); DROP(box->dialog);
    CALL(dispatcher,7,3);
}
#endif
