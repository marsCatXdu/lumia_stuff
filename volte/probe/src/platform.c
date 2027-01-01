#include "platform.h"

void event(Log log, const char *label, S32 value) {
    char line[96], rev[12];
    U32 len = 0, n = 0, v = (U32)value;
    while (*label && len < 76) line[len++] = *label++;
    line[len++] = '=';
    if (value < 0) { line[len++] = '-'; v = 0u - v; }
    do {
        U32 q = (U32)(((unsigned long long)v * 0xcccccccdu) >> 35);
        rev[n++] = (char)('0' + (v - 10u * q));
        v = q;
    } while (v);
    while (n) line[len++] = rev[--n];
    line[len] = 0;
    log(line);
}

static Handle file = BAD;
static Run *run;

static int append(Wide *dst, U32 capacity, const Wide *src) {
    U32 at = 0;
    while (at < capacity && dst[at]) ++at;
    while (at + 1 < capacity && *src) dst[at++] = *src++;
    if (at >= capacity) return 0;
    dst[at] = 0;
    return !*src;
}

static void write_line(const char *s) {
    char buf[192];
    U32 n = 0, wrote = 0;
    while (*s && n < sizeof(buf)-3) buf[n++] = *s++;
    buf[n++] = '\r'; buf[n++] = '\n'; buf[n] = 0;
    OutputDebugStringA(buf);
    if (file == BAD) return;
    if (!WriteFile(file, buf, n, &wrote, 0) || wrote != n || !FlushFileBuffers(file)) {
        run->file_error = GetLastError();
        CloseHandle(file);
        file = BAD;
    }
}

#if STATUS_PROBE == 39 || STATUS_PROBE == 40
int local_report_ok(void) {
    return file!=BAD && !run->file_error && !run->used_temp;
}
#endif
static void open_log(const Wide *folder) {
    Wide path[PATH_CAP];
    path[0] = 0;
    if (!folder || !*folder || !append(path, PATH_CAP, folder)) return;
    U32 n = 0;
    while (path[n]) ++n;
    if (path[n-1] != '\\' && !append(path, PATH_CAP, L"\\")) return;
    if (!append(path, PATH_CAP, run->filename)) return;
    /* CREATE_NEW, share for reading. Never overwrite an existing report. */
    file = CreateFileW(path, 0x40000000u, 1, 0, 1, 0x80, 0);
    run->file_error = file == BAD ? GetLastError() : 0;
}

#if STATUS_PROBE < 7 || (STATUS_PROBE >= 10 && STATUS_PROBE <= 16) || STATUS_PROBE == 18 || STATUS_PROBE == 19 || STATUS_PROBE == 20 || STATUS_PROBE >= 21
static int load(Client *client) {
    Wide path[PATH_CAP];
    U32 n = GetSystemDirectoryW(path, PATH_CAP);
    if (!n || n >= PATH_CAP || !append(path, PATH_CAP, L"\\qccium8960.dll")) {
        run->loader_error = n ? 122 : GetLastError();
        event(write_line, "system_directory_error", (S32)run->loader_error);
        return 0;
    }
    /* Load only the device's library from the OS system directory. */
    Handle dll = LoadLibraryExW(path, 0, 0);
    if (!dll) {
        run->loader_error = GetLastError();
        event(write_line, "load_error", (S32)run->loader_error);
        return 0;
    }
    write_line("qccium8960_loaded");
#define RESOLVE(slot, sym) do { \
    client->slot = (__typeof__(client->slot))GetProcAddress(dll, #sym); \
    if (!client->slot) { \
        run->loader_error = GetLastError(); run->missing_export = 1; \
        write_line("missing_export=" #sym); return 0; \
    } \
} while (0)
    RESOLVE(list, qmi_client_get_service_list);
    RESOLVE(open, qmi_client_init);
    RESOLVE(request, qmi_client_send_raw_msg_sync);
    RESOLVE(release, qmi_client_release);
#undef RESOLVE
    return 1;
}

#endif

U32 run_probe(void *context) {
    run = (Run *)context;
#if defined(PHONE_APP) && !defined(STATUS_PROBE)
    previous_report(run);
#endif
#if STATUS_PROBE == 40
    /* Inspection and the separately approved change run on different workers. */
    run->file_error=run->used_temp=run->saved=run->filename[0]=0;
#endif
    U32 tick = GetTickCount();
    append(run->filename, 48, L"LumiaQmiProbe-");
    for (U32 j=0;j<8;j++) run->filename[14+j] = "0123456789abcdef"[(tick>>(28-4*j)) & 15];
    run->filename[22] = 0;
    append(run->filename, 48, L".txt");
    open_log(run->folder);
    if (file == BAD) {
        Wide temp[PATH_CAP];
        U32 n = GetTempPathW(PATH_CAP, temp);
        if (n && n < PATH_CAP) { run->used_temp = 1; open_log(temp); }
    }
#if STATUS_PROBE == 40
    write_line("LumiaQmiProbe 0.40 | IMS registration | numeric status");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=ims_run(&api,write_line,run->folder,&run->ims);
#elif STATUS_PROBE >= 36
    write_line("LumiaQmiProbe " LTE_VERSION " | manual LTE call | status only");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=try_lte_call(&api,write_line,&run->trial);
    wipe_number(&run->trial);
#elif STATUS_PROBE == 35
    write_line("LumiaQmiProbe 0.35 | WP8.1 ARM | local voice status only");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=watch_call(&api,write_line,&run->watch);
#elif STATUS_PROBE == 34
    write_line("LumiaQmiProbe 0.34 | WP8.1 ARM | Windows-managed IPv4 trial");
    Client api;
    if (file==BAD || run->file_error || run->used_temp) run->exit_code=15;
    else if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=try_pair(&api,write_line,&run->paired,tick);
#elif STATUS_PROBE >= 32
#if STATUS_PROBE == 33
    write_line("LumiaQmiProbe 0.33 | WP8.1 ARM | local interface selection and bind order");
#else
    write_line("LumiaQmiProbe 0.32 | WP8.1 ARM | local interface and socket check");
#endif
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=check_path(&api,write_line,&run->path);
#elif STATUS_PROBE == 31
    write_line("LumiaQmiProbe 0.31 | WP8.1 ARM | paired profiles only");
    Client api;
    if (file==BAD || run->file_error || run->used_temp) run->exit_code=15;
    else if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=try_pair(&api,write_line,&run->paired,tick);
#elif STATUS_PROBE == 30
    write_line("LumiaQmiProbe 0.30 | WP8.1 ARM | secondary profile only");
    Client api;
    if (file==BAD || run->file_error || run->used_temp) run->exit_code=15;
    else if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=try_secondary(&api,write_line,&run->secondary,tick);
#elif STATUS_PROBE == 29
    write_line("LumiaQmiProbe 0.29 | WP8.1 ARM | WDS profile check | GET only");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=check_profiles(&api,write_line,&run->check);
#elif STATUS_PROBE >= 24
#if STATUS_PROBE == 28
    write_line("LumiaQmiProbe 0.28 | WP8.1 ARM | IPv4-only IMS profile | decimal");
#elif STATUS_PROBE == 27
    write_line("LumiaQmiProbe 0.27 | WP8.1 ARM | IPv4 IMS live samples | decimal");
#elif STATUS_PROBE == 26
    write_line("LumiaQmiProbe 0.26 | WP8.1 ARM | embedded IPv4 IMS PDN trial | decimal");
#elif STATUS_PROBE == 25
    write_line("LumiaQmiProbe 0.25 | WP8.1 ARM | embedded IMS PDN trial | decimal");
#else
    write_line("LumiaQmiProbe 0.24 | WP8.1 ARM | IMS PDN trial | decimal");
#endif
    Client api;
    if (file==BAD || run->file_error || run->used_temp) run->exit_code=15;
    else if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=try_session(&api,write_line,&run->session,tick);
#elif STATUS_PROBE == 23
    write_line("LumiaQmiProbe 0.23 | WP8.1 ARM | active and idle | decimal");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=compare_active(&api,write_line,&run->active);
#elif STATUS_PROBE >= 21
#if STATUS_PROBE == 22
    write_line("LumiaQmiProbe 0.22 | WP8.1 ARM | WDS transports | decimal");
#else
    write_line("LumiaQmiProbe 0.21 | WP8.1 ARM | cellular links | decimal");
#endif
    U32 failed=read_windows_links(write_line,&run->links.win);
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else {
        run->exit_code=read_links(&api,write_line,&run->links);
        if (!run->exit_code && failed) run->exit_code=1;
    }
#elif STATUS_PROBE == 20
    write_line("LumiaQmiProbe 0.20 | WP8.1 ARM | 3GPP profile check | decimal");
    U32 failed=compare_driver(write_line,&run->radio);
    Client api;
    init_profiles(&run->profiles);
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else {
        run->exit_code=read_profiles(&api,write_line,&run->profiles);
        if (!run->exit_code && failed) run->exit_code=1;
    }
#elif STATUS_PROBE == 19
    write_line("LumiaQmiProbe 0.19 | WP8.1 ARM | IMS notifications | decimal");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=probe_startup(&api,write_line,&run->startup);
#elif STATUS_PROBE == 18
    write_line("LumiaQmiProbe 0.18 | WP8.1 ARM | IMSA with DCM and RTP | decimal");
    Client api;
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=compare_services(&api,write_line,&run->comparison);
#elif STATUS_PROBE == 17
    write_line("LumiaQmiProbe 0.17 | WP8.1 ARM | DCM advertisement | decimal");
    run->exit_code=watch_dcm(write_line,&run->watch);
#elif STATUS_PROBE >= 13 && STATUS_PROBE <= 16
#if STATUS_PROBE == 16
    write_line("LumiaQmiProbe 0.16 | WP8.1 ARM | modem file and field masks | decimal");
#elif STATUS_PROBE == 15
    write_line("LumiaQmiProbe 0.15 | WP8.1 ARM | 925 SG files and VOICE | decimal");
#elif STATUS_PROBE == 14
    write_line("LumiaQmiProbe 0.14 | WP8.1 ARM | application types and IMS | decimal");
#else
    write_line("LumiaQmiProbe 0.13 | WP8.1 ARM | RIL and QMI reads | decimal");
#endif
    Client api;
#if STATUS_PROBE == 16
    init_fields(&run->radio);
    run->exit_code=compare_driver(write_line,&run->radio);
#else
    run->exit_code=read_radio(write_line,&run->radio);
#endif
#if STATUS_PROBE == 15
    const Card *apps=&run->radio.reads[CARD_INFO].apps;
    event(write_line,"apps",(S32)apps->total);
    event(write_line,"mf",(S32)apps->mf);
    event(write_line,"usim",(S32)apps->usim);
    event(write_line,"isim",(S32)apps->isim);
    run->exit_code|=compare_driver(write_line,&run->radio);
#endif
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else if (direct_reads(&api,write_line,&run->radio)) run->exit_code=1;
#elif STATUS_PROBE == 11 || STATUS_PROBE == 12
#if STATUS_PROBE == 12
    write_line("LumiaQmiProbe 0.12 | WP8.1 ARM | cellular inventory | decimal");
#else
    write_line("LumiaQmiProbe 0.11 | WP8.1 ARM | APN comparisons | decimal");
#endif
    Client api;
    init_roles(&run->roles);
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else run->exit_code=read_roles(&api,write_line,&run->roles);
#if STATUS_PROBE == 12
    U32 cm_failed=inventory(write_line,&run->roles,&run->inventory);
#else
    U32 cm_failed=check_names(write_line,&run->names);
#endif
    erase_apns();
    if (cm_failed && !run->exit_code) run->exit_code=1;
#elif STATUS_PROBE == 10
    write_line("LumiaQmiProbe 0.10 | WP8.1 ARM | WDS GETs and CM control | decimal");
    U32 cm_failed=check_names(write_line,&run->names);
    Client api;
    init_profiles(&run->profiles);
    if (!load(&api)) run->exit_code=run->missing_export ? 11 : 10;
    else {
        run->exit_code=read_profiles(&api,write_line,&run->profiles);
        if (cm_failed && !run->exit_code) run->exit_code=1;
    }
#elif STATUS_PROBE == 9
    write_line("LumiaQmiProbe 0.9 | WP8.1 ARM | local connection selection | decimal");
    run->exit_code = compare_routes(write_line, &run->routes);
#elif STATUS_PROBE == 8
    write_line("LumiaQmiProbe 0.8 | WP8.1 ARM | local host checks | decimal");
    run->exit_code = check_host(write_line, &run->host);
#elif STATUS_PROBE == 7
    write_line("LumiaQmiProbe 0.7 | WP8.1 ARM | local service lookup | decimal");
    run->exit_code = read_catalog(write_line, &run->catalog);
#else
#if STATUS_PROBE == 6
    write_line("LumiaQmiProbe 0.6 | WP8.1 ARM | IMSA event listener | decimal");
#elif STATUS_PROBE == 5
    write_line("LumiaQmiProbe 0.5 | WP8.1 ARM | GET only | decimal");
#elif STATUS_PROBE == 4
    write_line("LumiaQmiProbe 0.4 | WP8.1 ARM | GET only | decimal");
#else
    write_line("LumiaQmiProbe 0.3 | WP8.1 ARM | GET only | decimal");
#endif
    Client api;
    if (!load(&api)) run->exit_code = run->missing_export ? 11 : 10;
    else {
        probe(&api, write_line, &run->summary);
        run->exit_code = !run->summary.listed ? 12 :
            !run->summary.replies ? 13 :
            !run->summary.successes ? 14 :
#if STATUS_PROBE == 6
            !run->summary.reports[IMSA].opened ? 1 :
#endif
            (run->summary.failures || run->summary.malformed) ? 1 : 0;
    }
#endif
    if (file == BAD && !run->exit_code) run->exit_code = 15;
    event(write_line, "exit_code", (S32)run->exit_code);
    write_line("[end]");
    if (file != BAD) {
        run->saved = CloseHandle(file);
        file = BAD;
    }
    return run->exit_code;
}

#ifndef PHONE_APP
static Run standalone;
void start(void) {
    U32 n = GetModuleFileNameW(0, standalone.folder, PATH_CAP);
    if (!n || n >= PATH_CAP) n = 0;
    while (n && standalone.folder[n-1] != '\\') --n;
    standalone.folder[n] = 0;
    ExitProcess(run_probe(&standalone));
}
#endif
