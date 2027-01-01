/* WP8.1 ARM. One explicit user-confirmed operation, then a fresh read.
 * Private diagnostic for a phone whose original PolicyPeriod is 1800000. */
typedef unsigned char Byte;
typedef unsigned short U16;
typedef U16 Wide;
typedef unsigned int U32;
typedef int S32;
typedef void *Handle;
#define WIN __declspec(dllimport)
WIN void Sleep(U32);
WIN void ExitProcess(U32);
WIN void OutputDebugStringA(const char *);
WIN S32 RegOpenKeyExW(Handle, const Wide *, U32, U32, Handle *);
WIN S32 RegQueryValueExW(Handle, const Wide *, U32 *, U32 *, Byte *, U32 *);
WIN S32 RegSetValueExW(Handle, const Wide *, U32, U32, const Byte *, U32);
WIN S32 RegCloseKey(Handle);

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

static const Guid source_iid={0xcd770614,0x65c4,0x426c,{0x94,0x94,0x34,0xfc,0x43,0x55,0x48,0x62}};
static const Guid view_iid={0xfaab5cd0,0x8924,0x45ac,{0xad,0x0f,0xa0,0x8f,0xae,0x5d,0x03,0x24}};
static const Guid core_iid={0x0aacf7a4,0x5e1d,0x49df,{0x80,0x34,0xfb,0x6a,0x68,0xbc,0x5e,0xd1}};
static const Guid dialog_iid={0x2d161777,0xa66f,0x4ea5,{0xbb,0x87,0x79,0x3f,0xfa,0x49,0x41,0xf2}};
static const Guid command_iid={0xa21a8189,0x26b0,0x4676,{0xae,0x94,0x54,0x04,0x1b,0xc1,0x25,0xe8}};
static const Guid info_iid={0x36,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid unknown_iid={0,0,0,{0xc0,0,0,0,0,0,0,0x46}};
static const Guid inspect_iid={0xaf86e2e0,0xb12d,0x4c6a,{0x9c,0x5a,0xd7,0xaa,0x65,0x10,0x1e,0x90}};
static const Guid agile_iid={0x94ea2b94,0xe9cc,0x49e0,{0xc0,0xff,0xee,0x64,0xca,0x8f,0x5b,0x90}};

static Obj *window;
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
 * authorize an edit. Back and the default action select index zero. */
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
    if (!FAIL(rc)) rc=string(L"Lumia Timer Trial",&title);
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

#define HKLM ((Handle)0x80000002u)
enum { QUERY=1, SET=2, DWORD_TYPE=4, BASELINE=1800000, TWO_MIN=120000, ONE_MIN=60000 };
static const Wide key_path[]=
    L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\BackgroundModel\\Policy";
static const Wide value_name[]=L"PolicyPeriod";

static void error_text(const Wide *step, S32 rc) {
    add(step);
    if (rc==5) add(L" access denied");
    else if (rc==2 || rc==3) add(L" missing");
    else add(L" error");
    add(L" ("); number((U32)rc); add(L").");
}

static int query(Handle key, U32 *v) {
    U32 type=0, n=sizeof(*v);
    S32 rc=RegQueryValueExW(key,value_name,0,&type,(Byte *)v,&n);
    if (rc) { error_text(L"Read",rc); return 0; }
    if (type!=DWORD_TYPE || n!=sizeof(*v)) {
        add(L"Expected a four-byte REG_DWORD.");
        return 0;
    }
    return 1;
}

static int read_value(U32 *v) {
    Handle key=0;
    S32 rc=RegOpenKeyExW(HKLM,key_path,0,QUERY,&key);
    if (rc) { error_text(L"Open for read",rc); return 0; }
    int ok=query(key,v);
    RegCloseKey(key);
    return ok;
}

static int allowed(U32 old, U32 next) {
    return (old==BASELINE && next==TWO_MIN) ||
           (old==TWO_MIN && (next==ONE_MIN || next==BASELINE)) ||
           (old==ONE_MIN && next==BASELINE);
}

/* At most one RegSetValueExW. Validate the original type and current
 * value a second time on the write handle. No new key, ACL or retry. */
static void change(U32 old, U32 next) {
    Handle key=0;
    U32 now=0;
    begin(L"PolicyPeriod\n");
    if (!allowed(old,next)) { add(L"Unsupported change. No write."); return; }
    S32 rc=RegOpenKeyExW(HKLM,key_path,0,QUERY|SET,&key);
    if (rc) {
        error_text(L"Open for write",rc);
        add(L"\nNo write attempted.");
        return;
    }
    if (!query(key,&now)) {
        RegCloseKey(key);
        add(L"\nNo write attempted.");
        return;
    }
    if (now!=old) {
        RegCloseKey(key);
        add(L"Value changed to "); number(now);
        add(L" ms.\nNo write attempted.");
        return;
    }
    rc=RegSetValueExW(key,value_name,0,DWORD_TYPE,(const Byte *)&next,sizeof(next));
    RegCloseKey(key);
    if (rc) { error_text(L"Set",rc); add(L"\n"); }
    if (!read_value(&now)) {
        add(L"\nUnverified. Check with Policy Reader before continuing.");
        return;
    }
    if (rc || now!=next) {
        add(L"Read back "); number(now); add(L" ms.\n");
        add(L"Test paused. Check with Policy Reader.");
        return;
    }
    add(L"Verified "); number(now); add(L" ms.\n");
    if (now==BASELINE) add(L"30-minute baseline restored.");
    else {
        add(L"Reopen Timer Trial to restore 30 min.\n");
        add(L"No automatic reset.");
    }
    add(L"\nRestart normally and check with Policy Reader.");
}

static HR report(Obj *dispatcher) {
    return dialog(dispatcher,0,0,0);
}
static HR prompt(Obj *dispatcher,const Wide *left,const Wide *right,int *choice) {
    HR rc=dialog(dispatcher,left,right,choice);
    if (FAIL(rc)) {
        *choice=-1;
        begin(L"Dialog error ");
        number((U32)rc);
        add(L". No write attempted.");
        return report(dispatcher);
    }
    return rc;
}
static HR trial(Obj *dispatcher) {
    int choice=-1;
    U32 old=0,next=0;
    begin(L"PolicyPeriod\n");
    if (!read_value(&old)) { add(L"\nNo write attempted."); return report(dispatcher); }
    if (old==BASELINE) next=TWO_MIN;
    else if (old==ONE_MIN) next=BASELINE;
    else if (old==TWO_MIN) {
        add(L"Current 2 min (120000 ms).\n\nChoose a change to review. ");
        add(L"You can cancel on the next screen.");
        HR rc=prompt(dispatcher,L"Restore...",L"1 min...",&choice);
        if (FAIL(rc) || choice<0) return rc;
        next=choice==1 ? ONE_MIN : BASELINE;
    } else {
        add(L"Unexpected value "); number(old); add(L" ms.\nNo write attempted.");
        return report(dispatcher);
    }
    if (!allowed(old,next)) return (HR)0x80004005;
    begin(L"System-wide PolicyPeriod\n");
    number(old); add(L" to "); number(next); add(L" ms\n\n");
    if (next==BASELINE) add(L"Restore the original 30-minute period?");
    else {
        add(L"This can increase battery drain. It may persist after reboot. ");
        add(L"Reopen Timer Trial to restore 30 min.");
    }
    const Wide *label=next==BASELINE ? L"Restore" : next==TWO_MIN ? L"Set 2 min" : L"Set 1 min";
    HR rc=prompt(dispatcher,L"Cancel",label,&choice);
    if (FAIL(rc) || choice!=1) return rc;
    change(old,next);
    return report(dispatcher);
}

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
static HR class_name(Obj *o, Handle *h) { (void)o; return string(L"LumiaTimerTrial.App",h); }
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
        rc=trial(dispatcher);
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
    if (FAIL(rc)) OutputDebugStringA("LumiaTimerTrial: WinRT activation or UI failed.\r\n");
    ExitProcess(FAIL(rc)?(U32)rc:0);
}
