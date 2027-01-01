/* Fixed-length ASCII log. Registry and WNF operations are read-only. */
#include "core.h"
WIN Handle GetModuleHandleW(const Wide *);
WIN void *GetProcAddress(Handle,const char *);
WIN void GetLocalTime(U16 *);
WIN void GetSystemTime(U16 *);
WIN S32 WriteFile(Handle,const void *,U32,U32 *,void *);
typedef S32 (*QueryState)(const U32 *,void *,void *,U32 *,void *,U32 *);
static const Guid data_iid={0x5612147b,0xe843,0x45e3,{0x94,0xd8,0x06,0x16,0x9e,0x3c,0x8e,0x17}};
static const Guid item_iid={0x4207a996,0xca2f,0x42f7,{0xbd,0xe8,0x8b,0x10,0x45,0x7a,0x7f,0x30}};

/* App-private LocalSettings marker. This avoids the LocalFolder path and
 * the file APIs used for timing.log. Failures here must not prevent logging. */
static const Guid map_iid={0x1b0d3570,0x0877,0x5ec2,{0x8a,0x2c,0x3b,0x95,0x39,0x50,0x6a,0xca}};
static const Guid box_iid={0x629bdbc8,0xd932,0x4ff4,{0x96,0xb9,0x8d,0x96,0xc5,0xc1,0xe8,0x58}};
static const Guid value_iid={0x4bd682dd,0x7554,0x40e9,{0x9a,0x9b,0x82,0x65,0x4e,0xde,0x7e,0x62}};

static HR marker(U32 *value, int write) {
    Obj *statics=0,*data=0,*settings=0,*values=0,*map=0;
    Obj *box=0,*v=0,*property=0;
    Handle key=0;
    HR rc=factory(L"Windows.Storage.ApplicationData",&data_iid,&statics);
    if (!FAIL(rc)) rc=CALL(statics,6,&data);
    if (!FAIL(rc)) rc=CALL(data,10,&settings);             /* LocalSettings */
    if (!FAIL(rc)) rc=CALL(settings,8,&values);            /* Values */
    if (!FAIL(rc)) rc=CALL(values,0,&map_iid,&map);        /* IMap<string,object> */
    if (!FAIL(rc)) rc=string(L"Trace02.LastStage",&key);
    if (write) {
        Byte replaced=0;
        if (!FAIL(rc)) rc=factory(L"Windows.Foundation.PropertyValue",&box_iid,&box);
        if (!FAIL(rc)) rc=CALL(box,11,*value,&v);         /* CreateUInt32 */
        if (!FAIL(rc)) rc=CALL(map,10,key,v,&replaced);   /* Insert */
    } else {
        if (!FAIL(rc)) rc=CALL(map,6,key,&v);             /* Lookup */
        if (!FAIL(rc)) rc=CALL(v,0,&value_iid,&property);
        if (!FAIL(rc)) rc=CALL(property,12,value);         /* GetUInt32 */
    }
    WindowsDeleteString(key);
    DROP(property); DROP(v); DROP(box); DROP(map); DROP(values);
    DROP(settings); DROP(data); DROP(statics);
    return rc;
}
HR put_stage(U32 value) { return marker(&value,1); }
HR get_stage(U32 *value) { return marker(value,0); }

void get_clock(Sample *v) {
    v->tick=GetTickCount();
    GetSystemTime(v->utc);
    GetLocalTime(v->local);
}
void capture(Sample *v) { get_clock(v); read_policy(v); }
void read_policy(Sample *v) {
    static const U32 state[2]={0xA3BC0875,0x41C6072F};
    v->stamp=0; v->error=0xc000007a; v->period=0;
    /* Same zero-length query as the broker on this snapshot. No payload. */
    U32 n=0;
    Handle nt=GetModuleHandleW(L"ntdll.dll");
    QueryState query=nt ? (QueryState)GetProcAddress(nt,"NtQueryWnfStateData") : 0;
    if (query) v->error=(U32)query(state,0,0,&v->stamp,0,&n);
    Handle key=0;
    if (!RegOpenKeyExW((Handle)0x80000002u,
            L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\BackgroundModel\\Policy",
            0,1,&key)) {
        U32 type=0,period=0;
        n=4;
        if (!RegQueryValueExW(key,L"PolicyPeriod",0,&type,(Byte *)&period,&n)
            && type==4 && n==4) v->period=period;
        RegCloseKey(key);
    }
}

int log_path(Wide *dst) {
    static const Wide suffix[]=L"\\timing.log";
    Obj *statics=0,*current=0,*folder=0,*item=0;
    Handle path=0;
    int ok=0;
    if (!FAIL(factory(L"Windows.Storage.ApplicationData",&data_iid,&statics)) &&
        !FAIL(CALL(statics,6,&current)) && !FAIL(CALL(current,12,&folder)) &&
        !FAIL(CALL(folder,0,&item_iid,&item)) && !FAIL(CALL(item,12,&path))) {
        U32 len=0;
        const Wide *p=WindowsGetStringRawBuffer(path,&len);
        if (p && len>0 && len<245) {
            for (U32 i=0;i<len;++i) dst[i]=p[i];
            for (U32 i=0;i<sizeof(suffix)/sizeof(*suffix);++i) dst[len+i]=suffix[i];
            ok=1;
        }
    }
    WindowsDeleteString(path);
    DROP(item); DROP(folder); DROP(current); DROP(statics);
    return ok;
}
static void digits(char *p,U32 n,U32 k) {
    while(k) {
        U32 q=(U32)(((unsigned long long)n*0xcccccccdu)>>35);
        p[--k]=(char)('0'+n-10*q); n=q;
    }
}
static void clock_text(char *p,const U16 *s) {
    digits(p,s[4],2); p[2]=':'; digits(p+3,s[5],2); p[5]=':'; digits(p+6,s[6],2);
}
U32 append(const Sample *v,int start) {
    Wide path[260];
    if (!log_path(path)) return 0x80004005u;
    char row[RECORD];
    for (U32 i=0;i<RECORD;++i) row[i]=' ';
    const char *tag=start==2?"sNoMk":(start?"start":"entry");
    for (U32 i=0;i<5;++i) row[i]=tag[i];
    digits(row+6,v->utc[0],4); row[10]='-'; digits(row+11,v->utc[1],2);
    row[13]='-'; digits(row+14,v->utc[3],2); row[16]='T';
    clock_text(row+17,v->utc);
    row[25]='.'; digits(row+26,v->utc[7],3); row[29]='Z';
    clock_text(row+31,v->local);
    digits(row+40,v->tick,10); digits(row+51,v->stamp,10);
    for (U32 i=0;i<8;++i) row[62+i]="0123456789ABCDEF"[(v->error>>(28-i*4))&15];
    digits(row+71,v->period,10);
    row[81]='\r'; row[82]='\n';
    Handle h=CreateFileW(path,4,3,0,4,0x80,0); /* FILE_APPEND_DATA, OPEN_ALWAYS */
    if (h==INVALID) { U32 e=GetLastError(); return e ? e : 1; }
    U32 n=0;
    S32 ok=WriteFile(h,row,RECORD,&n,0);
    U32 err=ok ? (n==RECORD?0:29) : GetLastError();
    CloseHandle(h);
    return (!ok && !err) ? 1 : err;
}
