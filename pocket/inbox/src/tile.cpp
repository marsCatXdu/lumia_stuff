#include "ink.h"

// Windows Phone 8.1 primary tile. The UI and the system task host both link
// this unit. All shell calls are best effort and independent of mailbox commits.
namespace live {
static constexpr HR Missing = (HR)0x8000000b; // IMap.Lookup, E_BOUNDS
static bool permitted(const W* key) {
    W value[10];
    HR rc = getSetting(key, value, 10);
    // Existing installations have no tileOff key. Other failures fail closed.
    return rc == Missing || (rc >= 0 && same(value, L"no"));
}
bool enabled() {
    return permitted(L"tileOff");
}
bool previews() {
    return permitted(L"countOnly");
}
// A preference persists across app versions. The last diagnostic records
// the actual result of a paint, which can include automatic fallback.
static constexpr W localFontKey[] = L"tileLocalFont";
bool localFont() {
    return yes(localFontKey);
}

static HR send(bool badge, const W* markup) {
    Ptr manager, updater, io, doc, factoryObject, notification;
    if (badge) {
        TRY(factory(L"Windows.UI.Notifications.BadgeUpdateManager", IBadgeUpdateManagerStatics,
                    manager));
    } else {
        TRY(factory(L"Windows.UI.Notifications.TileUpdateManager", ITileUpdateManagerStatics, manager));
    }
    TRY(call(manager, 6, updater.out())); // Create...UpdaterForApplication()
    if (!markup)
        return call(updater, 7); // Clear
    Str xml(markup);
    TRY(create(L"Windows.Data.Xml.Dom.XmlDocument", IXmlDocumentIO, io));
    TRY(call(io, 6, xml.h));
    TRY(qi(io, IXmlDocument, doc));
    TRY(factory(L"Windows.UI.Notifications.TileNotification", ITileNotificationFactory, factoryObject));
    TRY(call(factoryObject, 6, doc.p, notification.out()));
    return call(updater, 6, notification.p); // Update. Default queue length is one.
}
template <class T> static int unread(const T* entries, int count) {
    Str marks;
    HR rc = getSettingString(L"read", marks);
    if (rc == Missing)
        return count;
    if (rc < 0)
        return -1;
    bool seen[MaxRows] = {};
    int result = count;
    const W* p = marks.text();
    while (*p) {
        if (!digit(*p)) {
            p++;
            continue;
        }
        u64 id = 0;
        while (digit(*p))
            id = id * 10 + *p++ - '0';
        for (int i = 0; i < count; i++) {
            if (entries[i].seq == id && !seen[i]) {
                seen[i] = true;
                result--;
                break;
            }
        }
    }
    return result;
}
// The phone can put LRM/RLM, bidi isolates and non-breaking spaces
// into a localized time. They affect sentence layout, but they must not
// generate a visible glyph or consume a cell on a single clock line.
static void clockLabel(W (&out)[48], const W* formatted) {
    bool gap = false;
    int count = 0;
    for (const W* p = formatted; *p && count < 46; ++p) {
        W c = *p;
        if (c == 0x061c || c == 0x00ad || (c >= 0x200b && c <= 0x200f) ||
            (c >= 0x202a && c <= 0x202e) || (c >= 0x2060 && c <= 0x206f) || c == 0xfeff ||
            c == 0xfffd || c == 0x25a1 || (c >= 0xfe00 && c <= 0xfe0f))
            continue;
        if (c <= 32 || (c >= 0x7f && c <= 0xa0) || (c >= 0x2000 && c <= 0x200a) || c == 0x2028 ||
            c == 0x2029 || c == 0x202f || c == 0x205f || c == 0x3000) {
            gap = count != 0;
            continue;
        }
        if (c >= 0xff01 && c <= 0xff5e)
            c -= 0xfee0;
        if (c == 0x2236 || c == 0xfe55)
            c = ':';
        if (c >= 0x0660 && c <= 0x0669)
            c = '0' + (c - 0x0660);
        if (c >= 0x06f0 && c <= 0x06f9)
            c = '0' + (c - 0x06f0);
        if (gap && c != ':' && out[count - 1] != ':')
            out[count++] = ' ';
        gap = false;
        out[count++] = c;
    }
    if (count)
        out[count] = 0;
}
static void stamp(W (&out)[48], u64 lastOK) {
    copy(out, lastOK ? L"–" : L"Not synced");
    if (!lastOK || lastOK > 253402300799999ULL)
        return;
    // Use the phone's time zone and 12/24-hour preference. Never substitute
    // the notification timestamp, the last attempt or the moment of rendering.
    Ptr f, clock;
    Str pattern(L"hour minute"), value;
    if (factory(L"Windows.Globalization.DateTimeFormatting.DateTimeFormatter",
                IDateTimeFormatterFactory, f) < 0 ||
        call(f, 6, pattern.h, clock.out()) < 0 ||
        call(clock, 14, lastOK * 10000ULL + 116444736000000000ULL, &value.h) < 0 || !*value.text())
        return;
    clockLabel(out, value.text());
}

using namespace ink;
using Path = W[260];
using Name = W[24];
using Xml = W[1380];
static H const InvalidFile = (H)-1;
WIN H CreateFileW(const W*, u32, u32, H, u32, u32, H);
WIN int WriteFile(H, const void*, u32, u32*, H);
WIN u32 GetFileSize(H, H);
static void filename(Name& name, int kind, int slot) {
    copy(name, L"pocket-a0.png");
    name[7] = L"smw"[kind];
    name[8] = (W)('0' + slot);
}
static HR writeImage(const Path& folder, const Name& name, const u8* bytes, u32 size) {
    Path path;
    copy(path, folder);
    add(path, name);
    // TRUNCATE_EXISTING for privacy clears. Never create placeholder files.
    H h = CreateFileW(path, 0x40000000, size ? 0 : 7, nullptr, size ? 2 : 5, 0x80, nullptr);
    // Start can still be decoding the previous generation during a quick
    // open/read/refresh sequence. Never truncate a file in use. Retry the
    // alternate slot only on the worker and only for sharing violations.
    for (int retry = 0; h == InvalidFile; ++retry) {
        HR error = winerr();
        if (!size || error != Busy || retry == 2)
            return error;
        Sleep(20);
        h = CreateFileW(path, 0x40000000, 0, nullptr, 2, 0x80, nullptr);
    }
    u32 done = 0;
    bool ok = !size || WriteFile(h, bytes, size, &done, nullptr);
    return CloseHandle(h) && ok && done == size ? 0 : Bad;
}
static void erase(const Path& folder, int slot) {
    for (int k = 0; k < 3; k++) {
        Name name;
        filename(name, k, slot);
        writeImage(folder, name, nullptr, 0);
    }
}
static void purge() {
    Path folder;
    if (tileFolder(folder) >= 0) {
        erase(folder, 0);
        erase(folder, 1);
    }
}
// A queued foreground repaint may predate a clear, unpair or opt-out
// even when the mailbox cursor and last sync time are unchanged.
static u32 generation;
static u32 revision() {
    return __atomic_load_n(&generation, __ATOMIC_ACQUIRE);
}
void clear() {
    __atomic_fetch_add(&generation, 1, __ATOMIC_ACQ_REL);
    send(false, nullptr);
    send(true, nullptr);
    purge();
}
static bool space(W c) {
    return c <= 32 || (c >= 0x7f && c <= 0xa0) || c == 0x3000 || (c >= 0x2000 && c <= 0x200b) ||
           (c >= 0x2028 && c <= 0x202f) || (c >= 0x2060 && c <= 0x206f) || c == 0x200e || c == 0x200f ||
           c == 0x061c || c == 0xad || c == 0xfeff;
}
template <int N> static void snippet(W (&dest)[N], const W* src, int max) {
    int n = 0, used = 0;
    while (*src) {
        bool gap = false;
        while (*src && (space(*src) || *src == 0x200c || *src == 0x200d ||
                        (*src >= 0xfe00 && *src <= 0xfe0f))) {
            gap = true;
            src++;
        }
        if (!*src)
            break;
        int units = cluster(src);
        int sep = gap && n ? 1 : 0;
        if (used + sep >= max || units + sep + n > N - 2) {
            dest[n++] = 0x2026;
            break;
        }
        if (sep)
            dest[n++] = ' ';
        for (int j = 0; j < units; j++)
            dest[n++] = *src++;
        used += 1 + sep;
    }
    dest[n] = 0;
}
static void preview(Item& item, const Message& m) {
    // The sender/title gets its own narrow column on Wide, outside the
    // 20-character body allowance. A title-only notification still has text.
    snippet(item.text, m.body, Limit);
    bool body = *item.text != 0;
    if (!body)
        snippet(item.text, m.title, Limit);
    if (body && !same(m.title, m.body))
        snippet(item.who, m.title, 12);
    if (!*item.who)
        snippet(item.who, m.app, 12);
    if (!*item.text)
        snippet(item.text, m.app, Limit);
    if (!*item.text)
        copy(item.text, L"Notification");
    if (same(item.text, item.who))
        item.who[0] = 0;
}
static void init(Page& page, int count, int remaining, u64 lastOK) {
    page = Page{};
    stamp(page.clock, lastOK);
    if (remaining > 0)
        number(page.number, remaining);
    if (!count)
        copy(page.summary, L"Inbox empty");
    else if (remaining < 0)
        copy(page.summary, L"Previews hidden");
    else if (!remaining)
        copy(page.summary, L"All read");
    else {
        number(page.summary, remaining);
        add(page.summary, L" unread");
    }
}
static void fill(Page& page, const Display& data) {
    init(page, data.count, unread(data.items, data.count), data.lastOK);
    if (previews())
        for (int i = 0; i < data.count && i < Rows; i++)
            preview(page.item[page.count++], data.items[i]);
}

// The legacy text bindings are only used when image generation or submission
// fails. There is deliberately no system badge, even in this reduced layout.
static void field(Xml& xml, int i, const W* text) {
    W escaped[132] = {};
    escape(escaped, 132, text, 80);
    add(xml, L"<text id=\"");
    number(xml, i);
    add(xml, L"\">");
    add(xml, *escaped ? escaped : L"\u00a0");
    add(xml, L"</text>");
}
static HR fallback(const Page& p) {
    Xml xml = L"<tile><visual version=\"2\" branding=\"none\">";
    W footer[72] = {};
    if (*p.number && p.count) {
        add(footer, p.number);
        add(footer, L" unread · ");
    }
    if (*p.clock && digit(*p.clock))
        add(footer, L"Synced ");
    add(footer, p.clock);
    for (int n = 4; n <= 5; n++) {
        add(xml, n == 4 ? L"<binding template=\"TileSquare150x150Text03\">"
                        : L"<binding template=\"TileWide310x150Text05\">");
        for (int i = 0; i < n - 1; i++) {
            const W* text = i < p.count ? p.item[i].text : L"";
            if (!p.count && i < 2)
                text = i == 0 ? L"Pocket Inbox" : p.summary;
            field(xml, i + 1, text);
        }
        field(xml, n, footer);
        add(xml, L"</binding>");
    }
    add(xml, L"</visual></tile>");
    return send(false, xml);
}
static HR images(int slot, bool small) {
    Xml xml = {};
    copy(xml, small ? L"<tile><visual version=\"3\" branding=\"none\">"
                    : L"<tile><visual version=\"2\" branding=\"none\">");
    for (int k = small ? 0 : 1; k < 3; k++) {
        Name name;
        filename(name, k, slot);
        add(xml, L"<binding template=\"");
        add(xml, k == 0   ? L"TileSquare71x71Image"
                 : k == 1 ? L"TileSquare150x150Image"
                          : L"TileWide310x150Image");
        add(xml, L"\"><image id=\"1\" src=\"ms-appdata:///local/");
        add(xml, name);
        add(xml, L"\" alt=\"Pocket Inbox\"/></binding>");
    }
    add(xml, L"</visual></tile>");
    return send(false, xml);
}
static HR paintSet(const Page& page, const Path& folder, int slot, Typesetter& type, const W*& stage) {
    // Complete the other set of files before giving any of their names to
    // the shell. Keep the currently visible set untouched on partial writes.
    bool small = true;
    for (int kind = 2; kind >= 0; kind--) {
        Name name;
        filename(name, kind, slot);
        const u8* bytes = nullptr;
        u32 n = 0;
        stage = L"tile drawing";
        HR rc = localtype::draw(type, page, kind, &bytes, &n);
        if (rc >= 0) {
            stage = kind == 2 ? L"wide file" : kind == 1 ? L"medium file" : L"small file";
            rc = bytes && n && n < 200 * 1024 ? writeImage(folder, name, bytes, n) : Bad;
        }
        if (rc < 0) {
            if (kind == 0)
                small = false;
            else
                return rc;
        }
    }
    stage = L"preview setting";
    if (!enabled() || (page.count && !previews()))
        return Denied;
    stage = L"image submission";
    HR rc = images(slot, small);
    if (rc < 0 && small)
        rc = images(slot, false);
    return rc;
}
// Settings may already be visible when the foreground repaint finishes.
static u32 reports;
u32 reportVersion() {
    return __atomic_load_n(&reports, __ATOMIC_ACQUIRE);
}
static void tileStatus(const W* label, const W* stage, HR rc, int count = 0) {
    W old[20] = {}, value[20] = {};
    if (rc < 0) {
        copy(value, L"0x");
        for (int shift = 28; shift >= 0; shift -= 4) {
            value[2 + (28 - shift) / 4] = L"0123456789ABCDEF"[((u32)rc >> shift) & 15];
        }
    }
    getSetting(L"tileError", old, 20);
    if (!same(value, old))
        putSetting(L"tileError", value);
    W previous[112] = {}, result[112] = {};
    copy(result, label);
    if (count > 0) {
        add(result, L" · ");
        number(result, count);
        add(result, count == 1 ? L" row" : L" rows");
    }
    if (stage && *stage) {
        add(result, L" · ");
        add(result, stage);
    }
    if (*value) {
        add(result, L" ");
        add(result, value);
    }
    getSetting(L"tileResult.0317", previous, 112);
    if (!same(previous, result))
        putSetting(L"tileResult.0317", result);
    __atomic_fetch_add(&reports, 1, __ATOMIC_RELEASE);
}
static void textOnly(const Page& page, const W* stage, HR reason) {
    HR rc = fallback(page);
    if (rc < 0) {
        if (!page.count)
            send(false, nullptr);
        tileStatus(L"Update failed", L"text submission", rc);
    } else
        tileStatus(L"Text tile", stage, reason);
}
// Both hosts already own tile.lock when publishing. LocalSettings can
// return E_POINTER even before we activate the system renderer. Keep
// crash detection separate from that API. An empty file means ready.
// A non-empty file with no exclusive owner means an interrupted draw.
static constexpr W markerName[] = L"tile-ink-v1.guard";
static HR clearMarker(const W* path) {
    // TRUNCATE_EXISTING with no sharing. Never truncate a live worker's marker.
    H h = CreateFileW(path, 0x40000000, 0, nullptr, 5, 0x80, nullptr);
    if (h == InvalidFile)
        return winerr();
    return CloseHandle(h) ? 0 : winerr();
}
HR retry() {
    // Only explicit actions in settings can request a retry.
    Path path;
    TRY(tileFolder(path));
    add(path, markerName);
    HR rc = clearMarker(path);
    return rc == Busy || rc == Absent ? 0 : rc;
}
HR setLocalFont(bool local) {
    if (!local && enabled())
        TRY(retry());
    return putSetting(localFontKey, local ? L"yes" : L"no");
}
struct RenderGuard {
    Path path;
    H handle = InvalidFile;
    const W* stage = L"guard open";
    HR begin(const Path& folder) {
        copy(path, folder);
        add(path, markerName);
        // OPEN_ALWAYS never destroys evidence of a previous crash.
        handle = CreateFileW(path, 0xc0000000, 0, nullptr, 4, 0x80, nullptr);
        if (handle == InvalidFile)
            return winerr();
        stage = L"guard size";
        u32 n = GetFileSize(handle, nullptr);
        if (n == 0xffffffffu)
            return winerr();
        if (n) {
            stage = L"paused";
            return Busy;
        }
        stage = L"guard mark";
        const u8 mark = 1;
        u32 done = 0;
        if (!WriteFile(handle, &mark, 1, &done, nullptr))
            return winerr();
        if (done != 1)
            return Bad;
        stage = L"guard verify";
        n = GetFileSize(handle, nullptr);
        if (n == 0xffffffffu)
            return winerr();
        return n == 1 ? 0 : Bad;
    }
    HR finish() {
        H h = handle;
        handle = InvalidFile;
        if (!CloseHandle(h))
            return winerr();
        return clearMarker(path);
    }
    void leaveMarked() {
        // Failed checks leave any previous marker intact. The backup
        // renderer must not hold the file against an explicit retry.
        if (handle != InvalidFile) {
            CloseHandle(handle);
            handle = InvalidFile;
        }
    }
    ~RenderGuard() { leaveMarked(); }
};
static void diagnostic(W (&mode)[72], const W* step, HR rc) {
    add(mode, L" · ");
    add(mode, step);
    add(mode, L" 0x");
    for (int shift = 28; shift >= 0; shift -= 4) {
        W h[2] = {L"0123456789ABCDEF"[((u32)rc >> shift) & 15], 0};
        add(mode, h);
    }
}
static HR paint(const Page& page, const Path& folder, int slot, const W*& stage, W (&mode)[72]) {
    // Read once after acquiring tile.lock. Foreground and timer draws
    // use the same choice for all sizes, including work queued earlier.
    const bool local = localFont();
    RenderGuard marker;
    const HR guard = local ? 0 : marker.begin(folder);
    HR result;
    {
        Typesetter type;
        if (!local && guard >= 0) {
            type.systemError = create(L"PocketInbox.TileInk", Painter, type.server);
            if (type.systemError < 0)
                type.failure = L"activation";
        } else if (guard < 0) {
            type.systemError = guard;
            type.failure = marker.stage;
            marker.leaveMarked();
        }
        result = paintSet(page, folder, slot, type, stage);
        // Show the renderer actually used, even when fallback succeeds.
        if (type.systemLines) {
            copy(mode, type.fonts.uiFont ? L"Segoe UI" : L"Segoe WP");
            if (type.localLines)
                add(mode, L" + local");
        } else
            copy(mode, L"local font");
        if (type.substitutions)
            add(mode, L", substitutions");
        if (guard == Busy && same(marker.stage, L"paused"))
            add(mode, L" · paused. Turn live tile off/on to retry.");
        else if (type.failure && type.systemError < 0)
            diagnostic(mode, type.failure, type.systemError);
        localtype::reset();
    }
    // All renderer and DirectWrite references must be released first.
    if (!local && guard >= 0) {
        HR clear = marker.finish();
        if (clear < 0)
            diagnostic(mode, L"guard clear", clear);
    }
    return result;
}
static void submit(Page& page, const Path& folder) {
    if (!enabled()) {
        clear();
        return;
    }
    if (!previews())
        page.count = 0;
    // Clear the shell's black circular badge, including one from 0.3.10.
    send(true, nullptr);
    W current[4] = {};
    getSetting(L"tileSlot", current, 4);
    int slot = *current == '1' ? 0 : 1;
    const W* stage = L"font data";
    W mode[72] = {};
    HR rc = paint(page, folder, slot, stage, mode);
    if (enabled() && page.count && !previews()) {
        clear();
        page.count = 0;
        rc = paint(page, folder, slot, stage, mode);
    }
    if (!enabled()) {
        clear();
        return;
    }
    if (rc >= 0) {
        putSetting(L"tileSlot", slot ? L"1" : L"0");
        tileStatus(L"Image sent", mode, 0, page.count);
    } else {
        erase(folder, slot);
        if (page.count && !previews()) {
            clear();
            page.count = 0;
        }
        textOnly(page, stage, rc);
    }
    // Keep the current summary intact while it is referenced by the shell.
    // The other set cannot retain a preview if content is hidden or empty.
    if (!page.count)
        erase(folder, 1 - slot);
    if (!enabled())
        clear();
    else if (page.count && !previews()) {
        clear();
        page.count = 0;
        textOnly(page, L"preview setting", Denied);
    }
}
static void publish(Page& page, const W* status = nullptr, u32 expected = 0) {
    if (status && revision() != expected)
        return;
    Path folder, path;
    HR directory = tileFolder(folder);
    if (directory < 0) {
        if (enabled() && (!page.count || previews()))
            textOnly(page, L"local folder", directory);
        return;
    }
    copy(path, folder);
    add(path, L"tile.lock");
    H lock = InvalidFile;
    // Only called from worker threads. Do not hold the mailbox lock while
    // waiting on a stale foreground preview indefinitely.
    for (int i = 0; i < 30; i++) {
        lock = CreateFileW(path, 0xc0000000, 0, nullptr, 4, 0x80, nullptr);
        if (lock != InvalidFile)
            break;
        HR error = winerr();
        if (error != Busy) {
            tileStatus(L"Update failed", L"file lock", error);
            return;
        }
        Sleep(20);
    }
    if (lock == InvalidFile)
        return;
    W latest[170] = {};
    if (status)
        getSetting(L"native.status", latest, 170);
    if (!status || (same(status, latest) && revision() == expected)) {
        submit(page, folder);
        if (status && revision() != expected && page.count)
            clear();
    }
    CloseHandle(lock);
}
static void scrub(void* mem, unsigned n) {
    auto p = (volatile u8*)mem;
    while (n--)
        *p++ = 0;
}
void background(const Store& store) {
    if (!enabled() || !*store.link.code) {
        clear();
        return;
    }
    Page page;
    init(page, store.count, unread(store.row, store.count), store.lastOK);
    // The mailbox lock protects the decoder. Retain only short snippets.
    static Message item;
    if (previews())
        for (int i = 0; i < store.count && i < Rows; i++) {
            if (!decodeRow(store.link, store.row[i], item)) {
                page.count = 0;
                break;
            }
            preview(page.item[page.count++], item);
        }
    scrub(&item, sizeof(item));
    publish(page);
    scrub(&page, sizeof(page));
}
void refresh(const Display& data) {
    if (!data.paired || !enabled()) {
        clear();
        return;
    }
    Page page;
    fill(page, data);
    publish(page);
    scrub(&page, sizeof(page));
}
// Repaints for open/read/settings do not start another poll or take the
// mailbox lock. A newer sync invalidates this snapshot before publication.
static Page pending;
static W snapshot[170];
static u32 queued;
static O* task;
static HR repaint(O*, O*) {
    publish(pending, snapshot, queued);
    scrub(&pending, sizeof(pending));
    return 0;
}
static HR workQuery(O* o, const Guid* id, O** out) {
    *out = nullptr;
    if (equal(id, Unknown) || equal(id, WorkItemHandler) || equal(id, Agile)) {
        *out = o;
        return 0;
    }
    return (HR)0x80004002;
}
static void* methods[] = {FUNC(workQuery), FUNC(retain), FUNC(release), FUNC(repaint)};
static O delegate = {methods, &WorkItemHandler};
bool schedule(const Display& data, const W* status) {
    if (task) {
        Ptr info;
        u32 state = 0;
        if (qi(task, IAsyncInfo, info) < 0 || call(info, 7, &state) < 0 || !state)
            return false;
        call(task, 2);
        task = nullptr;
    }
    if (!data.paired || !enabled()) {
        clear();
        return true;
    }
    queued = revision();
    copy(snapshot, status);
    fill(pending, data);
    Ptr pool;
    if (factory(L"Windows.System.Threading.ThreadPool", IThreadPoolStatics, pool) < 0 ||
        call(pool, 7, &delegate, -1, &task) < 0) {
        scrub(&pending, sizeof(pending));
        return false;
    }
    return true;
}
} // namespace live
