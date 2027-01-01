/* The only registered task is the package's own silent timer. */
#include "core.h"
static const Guid source_iid={0xcd770614,0x65c4,0x426c,{0x94,0x94,0x34,0xfc,0x43,0x55,0x48,0x62}};
static const Guid view_iid={0xfaab5cd0,0x8924,0x45ac,{0xad,0x0f,0xa0,0x8f,0xae,0x5d,0x03,0x24}};
static const Guid core_iid={0x0aacf7a4,0x5e1d,0x49df,{0x80,0x34,0xfb,0x6a,0x68,0xbc,0x5e,0xd1}};
static const Guid dialog_iid={0x2d161777,0xa66f,0x4ea5,{0xbb,0x87,0x79,0x3f,0xfa,0x49,0x41,0xf2}};
static const Guid command_iid={0xa21a8189,0x26b0,0x4676,{0xae,0x94,0x54,0x04,0x1b,0xc1,0x25,0xe8}};
static const Guid info_iid={0x36,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static Obj *window;
static Wide message[640];
static U32 used;

static void add(const Wide *s) {
    while (*s && used<639) message[used++]=*s++;
    message[used]=0;
}
static void number(U32 n) {
    Wide v[2]={0,0};
    U32 q=(U32)(((unsigned long long)n*0xcccccccdu)>>35);
    if (q) number(q);
    v[0]=(Wide)('0'+n-10*q);
    add(v);
}

static void begin(const Wide *s) {
    used=0;
    add(s);
}

/* Only a completed ShowAsync returning the exact second command can
 * start or stop a timer. Back and the default action select index zero. */
static HR command(Obj *factory_obj, Obj *list, const Wide *label, Obj **out) {
    Handle h=0;
    HR rc=string(label,&h);
    if (!FAIL(rc)) rc=CALL(factory_obj,6,h,out);  /* IUICommandFactory.Create */
    if (!FAIL(rc)) rc=CALL(list,13,*out);         /* IVector.Append */
    WindowsDeleteString(h);
    return rc;
}

static HR dialog(Obj *dispatcher, const Wide *left, const Wide *right, int *choice) {
    Obj *df=0,*dlg=0,*op=0,*info=0,*cf=0,*list=0;
    Obj *first=0,*second=0,*picked=0,*id=0,*id0=0,*id1=0;
    Handle text=0,title=0;
    if (choice) *choice=-1;
    HR rc=CALL(dispatcher,7,3);
    if (!FAIL(rc)) rc=factory(L"Windows.UI.Popups.MessageDialog",&dialog_iid,&df);
    if (!FAIL(rc)) rc=string(message,&text);
    if (!FAIL(rc)) rc=string(L"Lumia Timer Trace",&title);
    if (!FAIL(rc)) rc=CALL(df,7,text,title,&dlg);
    if (choice) {
        if (!FAIL(rc)) rc=factory(L"Windows.UI.Popups.UICommand",&command_iid,&cf);
        if (!FAIL(rc)) rc=CALL(dlg,8,&list);
        if (!FAIL(rc)) rc=command(cf,list,left,&first);
        if (!FAIL(rc)) rc=command(cf,list,right,&second);
        if (!FAIL(rc)) rc=CALL(dlg,10,0); /* default */
        if (!FAIL(rc)) rc=CALL(dlg,12,0); /* cancel */
    }
    if (!FAIL(rc)) rc=CALL(dlg,15,&op);
    if (!FAIL(rc)) rc=CALL(op,0,&info_iid,&info);
    U32 status=0;
    while (!FAIL(rc) && status==0) {
        rc=CALL(dispatcher,7,3);
        if (!FAIL(rc)) rc=CALL(info,7,&status);
        if (!status) Sleep(33);
    }
    if (choice && !FAIL(rc) && status==1) {
        rc=CALL(op,8,&picked); /* GetResults, completed only */
        if (!FAIL(rc) && picked && first && second) {
            rc=CALL(picked,0,&unknown_iid,&id);
            if (!FAIL(rc)) rc=CALL(first,0,&unknown_iid,&id0);
            if (!FAIL(rc)) rc=CALL(second,0,&unknown_iid,&id1);
            if (!FAIL(rc) && id && id0 && id1 && id0!=id1) {
                if (id==id0) *choice=0;
                if (id==id1) *choice=1;
            }
        }
    }
    DROP(id1); DROP(id0); DROP(id); DROP(picked);
    DROP(second); DROP(first); DROP(list); DROP(cf);
    DROP(info); DROP(op); DROP(dlg); DROP(df);
    WindowsDeleteString(title); WindowsDeleteString(text);
    return rc;
}

#define NS L"Windows.ApplicationModel.Background."
#define ENTRY L"LumiaTimerTrace.Recorder"
#define TASK L"LumiaTimerTraceTimer"
static const Guid access_iid={0xe826ea58,0x66a9,0x4d41,{0x83,0xd4,0xb4,0xc1,0x8c,0x87,0xb8,0x46}};
static const Guid registrations_iid={0x4c542f69,0xb000,0x42ba,{0xa0,0x93,0x6a,0x56,0x3c,0x65,0xe3,0xf8}};
static const Guid builder_iid={0x0351550e,0x3e64,0x4572,{0xa9,0x3a,0x84,0x07,0x5a,0x37,0xc9,0x17}};
static const Guid trigger_iid={0x84b3a058,0x6027,0x4b87,{0x97,0x90,0xbd,0xf3,0xf7,0x57,0xdb,0xd7}};
static const Guid timer_iid={0x38c682fe,0x9b54,0x45e6,{0xb2,0xf3,0x26,0x9b,0x87,0xa6,0xf7,0x34}};
/* IIterable<IKeyValuePair<Guid,IBackgroundTaskRegistration>> */
static const Guid iterable_iid={0x80fb0327,0x5a00,0x55cc,{0x85,0xdb,0xa8,0x52,0x71,0x99,0x81,0xb9}};
WIN S32 ReadFile(Handle,void *,U32,U32 *,void *);
WIN U32 GetFileSize(Handle,void *);
WIN U32 SetFilePointer(Handle,S32,void *,U32);
WIN U32 GetSystemDirectoryW(Wide *,U32);

static void hx(U32 n) {
    Wide v[9];
    for (U32 i=0;i<8;++i) v[i]=L"0123456789ABCDEF"[(n>>(28-4*i))&15];
    v[8]=0; add(v);
}
static HR error(Obj *disp,const Wide *label,HR code) {
    begin(label); add(L"\n0x"); hx((U32)code);
    return dialog(disp,0,0,0);
}

/* AllTasks is scoped to this package. Do not register twice or touch
 * another task. The stop path also checks our unique name. */
static HR registrations(Obj **out,U32 *n) {
    Obj *f=0;
    HR rc=factory(NS L"BackgroundTaskRegistration",&registrations_iid,&f);
    if (!FAIL(rc)) rc=CALL(f,6,out);
    if (!FAIL(rc)) rc=CALL(*out,7,n);
    DROP(f); return rc;
}
static HR stop_timer(Obj *map) {
    Obj *items=0,*it=0,*pair=0,*task=0;
    Handle name=0;
    HR rc=CALL(map,0,&iterable_iid,&items);
    if (!FAIL(rc)) rc=CALL(items,6,&it);
    if (!FAIL(rc)) rc=CALL(it,6,&pair);
    if (!FAIL(rc)) rc=CALL(pair,7,&task);
    if (!FAIL(rc)) rc=CALL(task,7,&name);
    if (!FAIL(rc)) rc=equal_string(name,TASK) ? CALL(task,12,0) : BAD;
    WindowsDeleteString(name);
    DROP(task); DROP(pair); DROP(it); DROP(items);
    return rc;
}
static HR request(Obj *disp) {
    Obj *f=0,*op=0,*info=0;
    HR rc=factory(NS L"BackgroundExecutionManager",&access_iid,&f);
    if (!FAIL(rc)) rc=CALL(f,6,&op);
    if (!FAIL(rc)) rc=CALL(op,0,&info_iid,&info);
    U32 state=0,access=0;
    while (!FAIL(rc) && !state) {
        rc=CALL(disp,7,3);
        if (!FAIL(rc)) rc=CALL(info,7,&state);
        if (!state) Sleep(25);
    }
    if (!FAIL(rc)) rc=state==1 ? CALL(op,8,&access) : BAD;
    if (!FAIL(rc) && (access==3 || access>=6)) rc=(HR)0x80070005;
    DROP(info); DROP(op); DROP(f);
    return rc;
}
static HR register_task(const Wide **where) {
    Handle cls=0,name=0,entry=0;
    Obj *obj=0,*builder=0,*tf=0,*timer=0,*trigger=0,*reg=0;
    *where=L"Create task builder";
    HR rc=string(NS L"BackgroundTaskBuilder",&cls);
    if (!FAIL(rc)) rc=RoActivateInstance(cls,&obj);
    if (!FAIL(rc)) rc=CALL(obj,0,&builder_iid,&builder);
    if (!FAIL(rc)) rc=string(TASK,&name);
    if (!FAIL(rc)) rc=string(ENTRY,&entry);
    if (!FAIL(rc)) rc=CALL(builder,10,name);
    if (!FAIL(rc)) rc=CALL(builder,6,entry);
    if (!FAIL(rc)) {
        *where=L"TimeTrigger(1, false)";
        rc=factory(NS L"TimeTrigger",&timer_iid,&tf);
    }
    if (!FAIL(rc)) rc=CALL(tf,6,1,0,&timer);
    if (!FAIL(rc)) rc=CALL(timer,0,&trigger_iid,&trigger);
    if (!FAIL(rc)) rc=CALL(builder,8,trigger);
    if (!FAIL(rc)) {
        *where=L"Register timer";
        rc=CALL(builder,12,&reg);
    }
    DROP(reg); DROP(trigger); DROP(timer); DROP(tf); DROP(builder); DROP(obj);
    WindowsDeleteString(entry); WindowsDeleteString(name); WindowsDeleteString(cls);
    return rc;
}

/* Verify that the installed package can activate the task class. Do not
 * invoke Run here. Only genuine host invocations should create entry rows. */
static HR check_recorder(void) {
    static const Guid task_iid={0x7d13d534,0xfd12,0x43ce,{0x8c,0x22,0xea,0x1f,0xf1,0x3c,0x06,0xdf}};
    Handle name=0;
    Obj *instance=0,*task=0;
    HR rc=string(ENTRY,&name);
    if (!FAIL(rc)) rc=RoActivateInstance(name,&instance);
    if (!FAIL(rc)) rc=CALL(instance,0,&task_iid,&task);
    DROP(task); DROP(instance);
    WindowsDeleteString(name);
    return rc;
}

/* Whole-file length + CRC32 for identification only. No DLL loading. */
static Byte block[4096];
static int fingerprint(const Wide *name,U32 size,U32 *out) {
    Wide path[260];
    U32 n=GetSystemDirectoryW(path,260);
    if (n==0 || n>=200) return 0;
    path[n++]='\\';
    while (*name && n<259) path[n++]=*name++;
    if (*name) return 0;
    path[n]=0;
    Handle f=CreateFileW(path,0x80000000u,7,0,3,0x80,0);
    if (f==INVALID) return 0;
    U32 crc=0xffffffffu;
    int ok=GetFileSize(f,0)==size;
    while (ok && size) {
        U32 want=size>sizeof(block) ? sizeof(block):size,got=0;
        if (!ReadFile(f,block,want,&got,0) || got!=want) { ok=0; break; }
        size-=got;
        for (U32 i=0;i<got;++i) {
            crc^=block[i];
            for (U32 j=0;j<8;++j) crc=(crc>>1)^((0u-(crc&1))&0xedb88320u);
        }
    }
    CloseHandle(f); *out=~crc; return ok;
}
static void identify(void) {
    U32 x=0;
    add(L"\nTrigger ");
    if (!fingerprint(L"Windows.ApplicationModel.Background.TimeBroker.dll",40960,&x)) add(L"?");
    else if (x==0xb33d924d) add(L"30s");
    else if (x==0xcc09f705) add(L"v1");
    else if (x==0xd0494cc0) add(L"backup");
    else hx(x);
    add(L"  Broker ");
    if (!fingerprint(L"TimeBrokerServer.dll",192512,&x)) add(L"?");
    else if (x==0x6afca5f9) add(L"30s");
    else if (x==0xe7e03f3a) add(L"wake");
    else if (x==0xe1302a2a) add(L"v1");
    else if (x==0x625d56c4) add(L"backup");
    else hx(x);
    add(L"\nPSM ");
    if (!fingerprint(L"PSMSRV.dll",122880,&x)) add(L"?");
    else if (x==0xa83fd247) add(L"match");
    else hx(x);
}

#define LIMIT 512
static char rows[LIMIT][RECORD];
static U32 parse(const char *p) {
    U32 n=0;
    for (U32 i=0;i<10;++i) n=n*10+(U32)(p[i]-'0');
    return n;
}
static U32 sec(U32 millis) {
    return (U32)(((unsigned long long)(millis+500u)*0x10624dd3u)>>38);
}
static int valid(const char *p) {
    if (p[81]!='\r' || p[82]!='\n') return 0;
    for (U32 j=40;j<=60;++j) if (j!=50 && (p[j]<'0'||p[j]>'9')) return 0;
    return p[0]=='e' || p[0]=='s';
}
static const Guid power_iid={0x25de8fd0,0x1c5b,0x11e1,{0xbd,0xdb,0x08,0x00,0x20,0x0c,0x9a,0x66}};

/* This is the current saving mode, not the battery threshold preference.
 * Read it in the foreground only. It need not stay fixed during a test. */
static void power_status(void) {
    Obj *power=0,*f=0;
    U32 mode=0,access=0;
    HR rc=factory(L"Windows.Phone.System.Power.PowerManager",&power_iid,&power);
    if (!FAIL(rc)) rc=CALL(power,6,&mode);
    add(L"\nSaver ");
    if (FAIL(rc) || mode>1) add(L"?");
    else add(mode ? L"ON" : L"off");
    DROP(power);
    rc=factory(NS L"BackgroundExecutionManager",&access_iid,&f);
    if (!FAIL(rc)) rc=CALL(f,10,&access); /* GetAccessStatus */
    add(L"  Access ");
    if (FAIL(rc)) add(L"?");
    else if (access==0) add(L"unset");
    else if (access<=2 || access==4 || access==5) add(L"allowed");
    else if (access==3 || access==6 || access==7) add(L"denied");
    else number(access);
    DROP(f);
}

static void recorder_status(void) {
    U32 stage=0;
    HR rc=get_stage(&stage);
    add(L"\nRun marker ");
    if (FAIL(rc)) add(L"?");
    else if (stage==STAGE_WAIT) add(L"waiting");
    else if (stage==STAGE_ENTER) add(L"entered");
    else if (stage==STAGE_SAVED) add(L"saved");
    else { add(L"error "); hx(stage); }
}

static void history(void) {
    Wide path[260];
    if (!log_path(path)) { recorder_status(); add(L"\nLocalState unavailable"); return; }
    Handle f=CreateFileW(path,0x80000000u,3,0,3,0x80,0);
    if (f==INVALID) { recorder_status(); add(L"\nNo log"); return; }
    U32 size=GetFileSize(f,0), skip=size>sizeof(rows)?size-sizeof(rows):0,got=0;
    int ok=size!=0xffffffffu && (!skip || SetFilePointer(f,(S32)skip,0,0)==skip)
           && ReadFile(f,rows,size-skip,&got,0) && got==size-skip;
    CloseHandle(f);
    U32 n=(U32)(((unsigned long long)got*((0x100000000ull+RECORD-1)/RECORD))>>32);
    if (!ok || n*RECORD!=got) { recorder_status(); add(L"\nLog read incomplete"); return; }
    U32 first=0,max=0,last=0;
    int marker_ok=1;
    for (U32 i=0;i<n;++i) {
        if (!valid(rows[i])) { recorder_status(); add(L"\nLog row invalid"); return; }
        if (rows[i][0]=='s') {
            marker_ok=rows[i][1]=='t';
            first=i+1; max=0; skip=0; continue;
        }
        U32 t=parse(rows[i]+40);
        if (i>first) {
            U32 delta=t-last;
            if (delta>0x7fffffffu) { first=i; max=0; }
            else if (delta>max) max=delta;
        }
        last=t;
    }
    if (marker_ok) recorder_status(); else add(L"\nRun marker ?");
    add(L"\n"); number(n-first); add(skip?L"+ rows":(n-first==1?L" row":L" rows"));
    if (n-first>=2) { add(L"   Max gap "); number(sec(max)); add(L"s"); }
    if (n==first) return;
    add(L"\nLocal         Gap    Stamp");
    for (U32 i=(n-first>6?n-6:first);i<n;++i) {
        const char *p=rows[i];
        add(L"\n");
        for (U32 j=31;j<39;++j) {
            Wide ch[2]={(Wide)p[j],0}; add(ch);
        }
        add(L"    ");
        if (i>first) { number(sec(parse(p+40)-parse(rows[i-1]+40))); add(L"s"); }
        else add(L"-");
        add(L"    ");
        U32 j=62;
        while (j<70 && p[j]=='0') ++j;
        if (j==70) number(parse(p+51)); else add(L"?");
    }
}
static void summary(const Sample *now) {
    if (now->period) { number(now->period); add(L" ms"); }
    else add(L"Policy ?");
    add(L"  Stamp ");
    if (now->error) { add(L"? "); hx(now->error); } else number(now->stamp);
}
static HR screen(Obj *disp) {
    Obj *map=0;
    U32 count=0;
    int choice=-1;
    HR rc=registrations(&map,&count);
    if (FAIL(rc) || count>1) {
        DROP(map);
        return error(disp,L"Check registrations",FAIL(rc)?rc:BAD);
    }
    Sample now;
    capture(&now);
    begin(count ? L"Active   ":L"Idle   ");
    summary(&now);
    identify();
    power_status();
    if (count) history();
    else add(L"\n\nStart a silent repeating timer?\nStores data on this phone.\nReopen to view or stop.");
    rc=dialog(disp,L"Close",count?L"Stop":L"Start",&choice);
    if (FAIL(rc) || choice!=1) { DROP(map); return rc; }
    if (count) {
        rc=stop_timer(map); DROP(map);
        if (FAIL(rc)) return error(disp,L"Stop timer",rc);
        begin(L"Trace timer stopped.");
        power_status();
        history();
        return dialog(disp,0,0,0);
    }
    DROP(map);
    rc=check_recorder();
    if (FAIL(rc)) return error(disp,L"Activate Recorder.dll",rc);
    rc=request(disp);
    if (FAIL(rc)) return error(disp,L"Background access",rc);
    capture(&now);
    /* Test the marker separately. A restricted LocalSettings API must not
     * prevent a diagnostic run. Never create a synthetic task entry. */
    U32 stage=0;
    HR marker_rc=put_stage(STAGE_WAIT);
    if (!FAIL(marker_rc)) marker_rc=get_stage(&stage);
    int marker_ok=!FAIL(marker_rc) && stage==STAGE_WAIT;
    /* Invalidate stale settings data in the session header if reset failed. */
    U32 status=append(&now,marker_ok ? 1 : 2);
    if (status) return error(disp,L"Open local log",(HR)status);
    const Wide *step=0;
    rc=register_task(&step);
    if (FAIL(rc)) return error(disp,step,rc);
    begin(L"Timer registered.\n");
    summary(&now);
    power_status();
    add(marker_ok ?
        L"\nMarker test OK" : L"\nMarker unavailable");
    add(L"\n\nFor the control, turn Saver off.\nClose, unplug and lock.");
    return dialog(disp,0,0,0);
}
static HR class_name(Obj *o, Handle *h) { (void)o; return string(L"LumiaTimerTrace.App",h); }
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
    rc=CALL(window,18); /* Activate the UI before showing the result. */
    if (!FAIL(rc)) rc=CALL(dispatcher,7,3);
    if (!FAIL(rc)) {
        rc=screen(dispatcher);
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
    if (FAIL(rc)) OutputDebugStringA("LumiaTimerTrace: WinRT activation or UI failed.\r\n");
    ExitProcess(FAIL(rc)?(U32)rc:0);
}
