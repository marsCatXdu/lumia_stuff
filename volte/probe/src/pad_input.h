#ifndef LUMIA_PAD_INPUT_H
#define LUMIA_PAD_INPUT_H
#include "pad.h"

/* WinRT slots from the RM-892 Windows.winmd. The event delegates are
 * IUnknown + Invoke, have static lifetime and only run on this UI thread. */
static int same(const Guid *,const Guid *);
static U32 retain(Obj *);
static U32 release(Obj *);
static const Guid pointer_iid={0x420e1bb6,0xe99d,0x5e64,{0x8e,0x25,0x07,0x46,0x7e,0x3c,0xae,0x9e}};
static HR pointer_qi(Obj *o,const Guid *iid,Obj **out) {
    if (!out) return (HR)0x80004003;
    *out=0;
    if (same(iid,&pointer_iid) || same(iid,&unknown_iid) || same(iid,&agile_iid)) {
        *out=o;
        return 0;
    }
    return (HR)0x80004002;
}
static struct {
    Wide digits[MAX_DEST+1];
    U32 length,active,down,id,dirty,action,overflow;
    float width,height;
} input;

static HR touch(Obj *,Obj *,Obj *);
static void *pointer_methods[]={pointer_qi,retain,release,touch};
static Obj press={pointer_methods,&pointer_iid},lift={pointer_methods,&pointer_iid};

static int valid_entry(void) {
    return !input.overflow && select_number(&app.trial,input.digits,input.length);
}
static HR touch(Obj *which,Obj *sender,Obj *args) {
    (void)sender;
    if (!input.active || input.action || !args) return 0;
    Obj *point=0;
    float pos[2]={0,0};
    U32 id=0;
    HR rc=CALL(args,6,&point);
    if (!FAIL(rc) && point) {
        rc=CALL(point,7,&pos);
        if (!FAIL(rc)) rc=CALL(point,9,&id);
    } else rc=(HR)0x80004003;
    DROP(point);
    input.dirty=1;
    if (FAIL(rc)) { input.down=0; return 0; }
    U32 key=pad_hit(pos[0]*384.0f/input.width,pos[1]*640.0f/input.height);
    if (which==&press) {
        input.down=key;
        input.id=id;
        return 0;
    }
    U32 down=input.down;
    input.down=0;
    if (id!=input.id || !key || key!=down) return 0;
    if (key==PAD_CANCEL || key==PAD_PEOPLE) input.action=key;
    else if (key==PAD_REVIEW) {
        if (valid_entry()) input.action=PAD_REVIEW;
    } else if (key==PAD_ERASE) {
        input.overflow=0;
        if (input.length) input.digits[--input.length]=0;
    } else if (key!='+' || !input.length) {
        U32 max=MAX_DIGITS+(input.digits[0]=='+');
        if (input.length<max) input.digits[input.length++]=(Wide)key;
        else input.overflow=1; /* Never offer a truncated number. */
    }
    return 0;
}
static int visible(void) {
    Byte yes=0;
    return window && !FAIL(CALL(window,17,&yes)) && yes;
}
/* Don't race a picker return or put the next dialog under the same tap.
 * The dispatcher must process events while the window regains visibility. */
static int settle(Obj *dispatcher,U32 ticks) {
    U32 consecutive=0;
    for (U32 i=0;i<120;++i) {
        if (FAIL(CALL(dispatcher,7,3))) return 0;
        if (visible()) {
            if (++consecutive>=ticks) return 1;
        } else consecutive=0;
        Sleep(33);
    }
    return 0;
}

static U32 enter_number(Obj *dispatcher) {
    U32 result=PAD_NONE;
    float bounds[4]={0};
    unsigned long long a=0,b=0;
    if (!settle(dispatcher,2)) return PAD_CANCEL;
    if (FAIL(CALL(window,7,&bounds)) || !(bounds[2]>0 && bounds[3]>0) || !pad_open(window))
        return PAD_NONE;
    input.width=bounds[2]; input.height=bounds[3];
    if (FAIL(CALL(window,46,&press,&a))) goto done;
    if (FAIL(CALL(window,48,&lift,&b))) goto unpress;
    input.dirty=input.active=1;
    U32 i=0;
    for (;i<5400 && !input.action;++i) {
        if (input.dirty) {
            input.dirty=0;
            if (!pad_draw(input.digits,input.down,valid_entry(),input.overflow)) break;
        }
        if (FAIL(CALL(dispatcher,7,3)) || !visible()) { input.action=PAD_CANCEL; break; }
        if (!input.action) Sleep(33);
    }
    result=input.action;
    if (!result && (i==5400 || input.length)) result=PAD_CANCEL;
    input.active=0;
    if (FAIL(CALL(window,49,b))) result=PAD_CANCEL;
unpress:
    if (FAIL(CALL(window,47,a))) result=PAD_CANCEL;
done:
    for (U32 i=0;i<sizeof(input);++i) ((volatile Byte *)&input)[i]=0;
    if (result!=PAD_REVIEW) wipe_number(&app.trial);
    pad_close();
    return result;
}
#endif
