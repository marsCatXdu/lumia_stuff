#include "core.h"
static const Guid task_iid={0x7d13d534,0xfd12,0x43ce,{0x8c,0x22,0xea,0x1f,0xf1,0x3c,0x06,0xdf}};
static const Guid activation_iid={0x35,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static HR class_name(Obj *o,Handle *h) { (void)o; return string(L"LumiaTimerTrace.Recorder",h); }
static HR trust(Obj *o,U32 *n) { (void)o; *n=0; return 0; }
static HR run(Obj *o,Obj *instance) {
    (void)o; (void)instance;
    Sample event;
    get_clock(&event);
    /* Preserve the entry timestamp before touching either storage path. */
    put_stage(STAGE_ENTER);
    read_policy(&event);
    /* All work is synchronous and finishes inside IBackgroundTask.Run. */
    U32 err=append(&event,0);
    put_stage(err ? err : STAGE_SAVED);
    return err ? BAD : 0;
}
static void *task_methods[]={qi,retain,release,iids,class_name,trust,run};
static Obj task={task_methods,&task_iid};
static HR activate(Obj *o,Obj **out) { (void)o; *out=&task; return 0; }
static void *factory_methods[]={qi,retain,release,iids,class_name,trust,activate};
static Obj server={factory_methods,&activation_iid};
HR DllGetActivationFactory(Handle name, Obj **out) {
    *out=0;
    if (!equal_string(name,L"LumiaTimerTrace.Recorder")) return (HR)0x80040111;
    *out=&server;
    return 0;
}
HR DllCanUnloadNow(void) { return 1; }
