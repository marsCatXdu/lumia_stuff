#include "abi.h"
#include "launch.h"
#include "schedule.h"
#include "xaml.h"

enum Screen { Hub, Welcome, Results, Reading, Settings, Confirm };
enum Action {
    Refresh,
    Search,
    Options,
    ReadAll,
    Connect,
    MarkUnread,
    Erase,
    Remove,
    Accept,
    Cancel,
    TestBanner,
    Automatic,
    Banners,
    LiveTile,
    Previews,
    TileFont,
    All,
    Unread,
    Apps,
    Matches,
    Query,
    Pivot,
    Back,
    Tick,
    Visible,
    Loaded,
    TabAll,
    TabUnread,
    TabApps,
    Resized,
    ActionCount
};
static const W* names[] = {L"Refresh",    L"Search",    L"Options", L"ReadAll",  L"Connect",
                           L"MarkUnread", L"Clear",     L"Forget",  L"Accept",   L"Cancel",
                           L"TestBanner", L"Automatic", L"Banners", L"LiveTile", L"Previews",
                           L"TileFont",   L"All",       L"Unread",  L"Apps",     L"Matches",
                           L"Query",      L"Hub"};
static const W* screens[] = {L"InboxView", L"Welcome", L"Results", L"Reading", L"Settings", L"Confirm"};
static const W* empty[] = {L"AllEmpty", L"UnreadEmpty", L"AppsEmpty", L"MatchesEmpty"};
static O *window, *page, *reader, *itemTemplate, *pulse, *accent, *host, *app, *inner;
static Screen screen = Welcome, parent = Hub;
static Work confirmation;
static bool updating, ready, registrationChecked, refreshWhenDone;
static Display shown;
static W filter[104], scope[261], marks[MaxRows * 21 + 2];
static u64 readIds[MaxRows], selected;
static int readCount, limit[4] = {32, 32, 32, 32}, indexMap[4][MaxRows + 1], sizes[4];
// Cached indices are valid only in the current mailbox snapshot, query and app scope.
static bool reusable[4], marked[4][MaxRows + 1];
static O* normalTitle;
static int fillList = -1, paintedList = -1;
static O* thread;
static Work job;
static HR jobResult, notice;
static u32 searchDue, checkAt;
static bool searchPending, focusPending;
static bool primeTile = true, badgePending;
static int stage;
enum class Phase { Waiting, ReadLocal, CreatePage, Layout, Draw, Register, Live, Error };
static Phase phase = Phase::Waiting;
static bool rootLoaded, startupTick;
static int busyTicks, layoutTicks, basicTab;
static void setupAfterActivation();
static void checkpoint(int code, const W* operation) {
    stage = code;
    W s[100] = {};
    number(s, code);
    add(s, L"  ");
    add(s, operation);
    boot::mark(s);
}
static void tick();
static void dispatch(Action, O*);
static void syncSettings();
static void updateStatus();
static void paint(int budget = 0);
static void focusSearch();
static void begin(Work);

static HR find(O* root, const W* name, const Guid& id, Ptr& out) {
    Ptr fe, value;
    Str key(name);
    TRY(qi(root, IFrameworkElement, fe));
    TRY(call(fe, 51, key.h, value.out()));
    if (!value.p)
        return Absent;
    return qi(value, id, out);
}
static HR control(const W* name, const Guid& id, Ptr& out) {
    return find(page, name, id, out);
}
static HR text(const W* name, const W* value, O* root = nullptr, bool highlight = false) {
    Ptr t;
    Str s(value);
    if (root) {
        TRY(find(root, name, ITextBlock, t));
    } else {
        TRY(control(name, ITextBlock, t));
    }
    if (highlight && accent)
        call(t, 19, accent);
    return call(t, 27, s.h);
}
static void show(const W* name, bool on) {
    Ptr e;
    if (control(name, IUIElement, e) >= 0)
        call(e, 22, on ? 0 : 1);
}
static void enable(Action a, bool enabled) {
    Ptr c;
    if (control(names[a], IControl, c) >= 0)
        call(c, 23, (int)enabled);
}
static void scrollTop(const W* name) {
    Ptr c;
    if (control(name, IScrollViewer, c) >= 0)
        call(c, 59, 0.0);
}
static bool switched(Action a) {
    Ptr t;
    u8 value = 0;
    if (control(names[a], IToggleSwitch, t) >= 0)
        call(t, 6, &value);
    return value != 0;
}
static void toggle(Action a, bool on) {
    Ptr t;
    if (control(names[a], IToggleSwitch, t) >= 0)
        call(t, 7, (int)on);
}
static int fontChoice() {
    if (boot::basic)
        return switched(TileFont) ? 1 : 0;
    Ptr picker;
    int index = -1;
    if (control(names[TileFont], ISelector, picker) >= 0)
        call(picker, 6, &index);
    return index;
}
static void showFontChoice() {
    int index = live::localFont() ? 1 : 0;
    if (boot::basic) {
        toggle(TileFont, index != 0);
        return;
    }
    // Do not reset the picker when a tile status report arrives.
    Ptr picker;
    if (fontChoice() != index && control(names[TileFont], ISelector, picker) >= 0)
        call(picker, 7, index);
}
static HR delegateQuery(O*, const Guid*, O**);
#include "navigation.h"

namespace heading {
// Keep the original Pivot.Title available if this phone cannot present a Grid.
// Both objects belong to the single foreground view and have independent namescopes.
static O *custom, *original;
static int pending;
static HR install() {
    Ptr pivot, plain, grid, stamp;
    Str xml(InboxTitleXml);
    TRY(control(names[Pivot], IPivot, pivot));
    TRY(call(pivot, 6, plain.out()));
    if (!plain.p)
        return Absent;
    TRY(call(reader, 6, xml.h, grid.out()));
    TRY(find(grid, L"LastSync", ITextBlock, stamp));
    TRY(call(pivot, 7, grid.p));
    original = plain.p;
    custom = grid.p;
    plain.p = grid.p = nullptr;
    return 0;
}
static void requestLayout() {
    if (custom)
        pending = 3;
}
static void checkLayout() {
    if (!pending || screen != Hub || motion::current.story)
        return;
    Ptr root, header, pivot;
    double width = 0, titleWidth = 0, height = 0;
    // Measure the mounted content after status bar padding and rotation. The
    // Pivot template supplies the left inset. Leave the same inset on the right.
    if (qi(page, IFrameworkElement, root) < 0 || call(root, 13, &width) < 0 || !(width > 38))
        return;
    --pending;
    if (qi(custom, IFrameworkElement, header) >= 0) {
        if (pending == 2 && call(header, 16, width - 38.0) >= 0)
            return; // Let XAML arrange the title before checking its height.
        if (call(header, 13, &titleWidth) >= 0 && titleWidth > 0 && call(header, 14, &height) >= 0 &&
            height > 0) {
            pending = 0;
            return;
        }
    }
    if (!pending && control(names[Pivot], IPivot, pivot) >= 0 && call(pivot, 7, original) >= 0) {
        call(original, 2);
        call(custom, 2);
        original = custom = nullptr;
        updateStatus();
    }
}
} // namespace heading

static void display(Screen s, bool reverse = false) {
    motion::finish();
    Screen from = screen;
    const bool animate = s != from && motion::allowed();
    screen = s;
    fillList = -1;
    if (s != Results) {
        focusPending = false;
        searchPending = false;
    }
    for (int i = 0; i < 6; i++)
        show(screens[i], i == (int)s || (animate && i == (int)from));
    // The toolbar and Pivot move as a unit, so the list has the
    // same viewport throughout the turn in either direction.
    if (s == Hub) {
        show(L"PageStatus", false);
        heading::requestLayout();
    }
    if (rootLoaded && (s == Reading || (s == Settings && !reverse) || s == Welcome))
        scrollTop(screens[s]);
    // Finish preparing the destination before the compositor clock starts.
    // In particular, never clear and refill an incoming list after Begin.
    if (ready && (s == Hub || s == Results)) {
        searchPending = false;
        paint(animate ? 12 : 0);
    } else {
        if (ready && s == Settings)
            syncSettings();
        updateStatus();
    }
    if (animate)
        motion::start(from, s, reverse);
    if (!motion::current.story)
        focusSearch();
}
// DateTimeFormatter uses the Lumia time zone and user clock format.
static void clockText(W* out, u64 ms, bool full) {
    cp(out, 48, ms ? L"—" : L"never");
    if (!ms || ms > 253402300799999ULL)
        return;
    static O* formats[3] = {};
    int index = full ? 2 : (now() >= ms + 86400000ULL ? 1 : 0);
    if (!formats[index]) {
        Ptr f;
        Str spec(index == 2 ? L"shortdate shorttime" : index == 1 ? L"shortdate" : L"hour minute");
        if (factory(L"Windows.Globalization.DateTimeFormatting.DateTimeFormatter",
                    IDateTimeFormatterFactory, f) < 0 ||
            call(f, 6, spec.h, &formats[index]) < 0)
            return;
    }
    Str value;
    if (call(formats[index], 14, ms * 10000ULL + 116444736000000000ULL, &value.h) >= 0)
        cp(out, 48, value.text());
}
static void errorText(W* out, HR code) {
    W s[196] = {};
    const W* msg = code == Busy             ? L"Sync is busy. Try again shortly."
                   : code == Auth           ? L"Couldn’t verify a message. Check the pairing codes."
                   : code == OldStream      ? L"The relay inbox changed. Check the server."
                   : code == (HR)0x8004f012 ? L"Relay profile missing. Use the updater with relay.txt."
                   : code == (HR)0x8004f013
                       ? L"Saved inbox could not be opened. Data left intact. Check relay.txt."
                   : code == (HR)0x8004f014 ? L"Check the complete Lumia code and relay address."
                   : code == (HR)0x80190191 ? L"Relay rejected the read code."
                   : code == (HR)0x80072f0d ? L"HTTPS certificate not trusted. Check your Lumia root."
                   : code == (HR)0x80072ee2 ? L"Sync timed out."
                   : code == Denied         ? L"Access denied. Check Battery Saver."
                                            : L"Operation failed.";
    copy(s, msg);
    add(s, L"  0x");
    for (int i = 7; i >= 0; i--) {
        W c[2] = {L"0123456789ABCDEF"[((u32)code >> (i * 4)) & 15], 0};
        add(s, c);
    }
    cp(out, 196, s);
}
static void updateStatus() {
    // The header always describes the last successful sync. An in-flight or
    // failed attempt can change the message below the list independently.
    W stamp[64] = {}, t[48];
    if (shown.paired && shown.lastOK) {
        clockText(t, shown.lastOK, false);
        copy(stamp, L"Synced ");
        add(stamp, t);
    } else if (shown.paired) {
        copy(stamp, L"Not synced");
    }
    const bool hasStamp =
        (boot::basic || heading::custom) && text(L"LastSync", stamp, heading::custom) >= 0;
    W s[256] = {};
    HR rc = notice < 0 ? notice : shown.error;
    if (thread && !(job == Read && shown.paired))
        copy(s, job == Read                  ? L"Opening inbox…"
                : job == Sync || job == Pair ? L"Syncing…"
                                             : L"Saving…");
    else if (rc < 0)
        errorText(s, rc);
    else if (schedule::last < 0 && shown.paired) {
        W e[196];
        errorText(e, schedule::last);
        copy(s, L"Background sync  ");
        add(s, e);
    } else if (shown.paired && screen == Hub) {
        if (shown.more)
            copy(s, L"More on relay · sync again");
        if (!schedule::active && !schedule::pending)
            add(s, *s ? L"  ·  automatic sync off" : L"Automatic sync off");
        if (!hasStamp && !*s)
            copy(s, stamp);
    }
    const W* status = screen == Hub ? L"Status" : L"PageStatus";
    text(status, s);
    show(status, s[0] != 0 && screen != Reading && screen != Confirm);
}
static bool read(u64 id) {
    for (int i = 0; i < readCount; i++)
        if (readIds[i] == id)
            return true;
    return false;
}
static void loadMarks() {
    readCount = 0;
    getSetting(L"read", marks, sizeof(marks) / sizeof(*marks));
    W* p = marks;
    while (*p && readCount < MaxRows) {
        if (!digit(*p)) {
            p++;
            continue;
        }
        u64 v = 0;
        while (digit(*p))
            v = v * 10 + *p++ - '0';
        readIds[readCount++] = v;
    }
}
static void saveMarks(u64 id, bool value, bool all = false) {
    if (!all && read(id) == value)
        return;
    // One write, no immediate LocalSettings readback on the tap path.
    // Each sequence takes at most 20 digits and a separator.
    u64 next[MaxRows];
    int n = 0;
    W* p = marks;
    *p++ = '[';
    for (int i = 0; i < shown.count; i++) {
        u64 seq = shown.items[i].seq;
        if (all || (seq == id ? value : read(seq))) {
            if (n)
                *p++ = ',';
            next[n++] = seq;
            num(p, seq);
            p += len(p);
        }
    }
    *p++ = ']';
    *p = 0;
    notice = putSetting(L"read", marks);
    if (notice >= 0) {
        for (int i = 0; i < n; i++)
            readIds[i] = next[i];
        readCount = n;
        badgePending = true;
        reusable[2] = false; // Each Apps row summarizes multiple read flags.
    }
}
static W lower(W c) {
    return c >= 'A' && c <= 'Z' ? c + 32 : c;
}
static bool contains(const W* s, const W* key) {
    if (!*key)
        return true;
    while (*s) {
        int i = 0;
        while (key[i] && lower(s[i]) == lower(key[i]))
            i++;
        if (!key[i])
            return true;
        s++;
    }
    return false;
}
static bool included(int list, int idx) {
    const auto& m = shown.items[idx];
    if (list == 1)
        return !read(m.seq);
    if (list == 2) {
        for (int i = 0; i < idx; i++)
            if (same(m.package, shown.items[i].package))
                return false;
    }
    if (list == 3) {
        if (*scope)
            return same(scope, m.package);
        return contains(m.app, filter) || contains(m.title, filter) || contains(m.body, filter) ||
               contains(m.package, filter);
    }
    return true;
}
static void line(W* out, int n, const W* source) {
    cp(out, n, source);
    for (W* p = out; *p; p++)
        if (*p == '\r' || *p == '\n')
            *p = ' ';
    int end = len(out);
    if (end && out[end - 1] >= 0xd800 && out[end - 1] <= 0xdbff)
        out[end - 1] = 0;
}
static HR appendRow(O* vector, int list, int idx) {
    Ptr item;
    W heading[250] = {}, time[48] = {}, preview[280] = {};
    const W* appName = L"";
    bool fresh = false;
    if (idx < 0)
        copy(heading, L"more…");
    else {
        auto& m = shown.items[idx];
        clockText(time, m.at, false);
        if (list == 2) {
            int total = 0, unread = 0;
            for (int i = 0; i < shown.count; i++)
                if (same(m.package, shown.items[i].package)) {
                    total++;
                    if (!read(shown.items[i].seq))
                        unread++;
                }
            line(heading, 250, m.app);
            number(preview, unread);
            add(preview, L" unread  ·  ");
            number(preview, total);
            add(preview, L" total");
            fresh = unread != 0;
            time[0] = 0;
        } else {
            appName = m.app;
            line(heading, 250, *m.title ? m.title : m.body);
            if (*m.title)
                line(preview, 280, m.body);
            fresh = !read(m.seq);
        }
    }
    if (boot::basic) {
        // A real TextBlock per list item avoids the template and its name scope entirely.
        W entry[840] = {};
        if (*appName) {
            add(entry, appName);
            add(entry, L"   ");
            add(entry, time);
            add(entry, L"\n");
        }
        add(entry, heading);
        if (*preview) {
            add(entry, L"\n");
            add(entry, preview);
        }
        add(entry, L"\n");
        TRY(create(L"Windows.UI.Xaml.Controls.TextBlock", ITextBlock, item));
        Str content(entry);
        TRY(call(item, 27, content.h));
        if (fresh && accent)
            call(item, 19, accent);
        return call(vector, 13, item.p);
    }
    TRY(call(itemTemplate, 6, item.out()));
    if (!item.p)
        return Bad;
    TRY(text(L"Time", time, item));
    TRY(text(L"App", appName, item));
    if (!normalTitle) {
        Ptr label;
        if (find(item, L"Title", ITextBlock, label) >= 0)
            call(label, 18, &normalTitle); // Original white brush, before accent coloring.
    }
    TRY(text(L"Title", heading, item, fresh || idx < 0));
    TRY(text(L"Preview", preview, item));
    if (!*appName || !*preview) {
        Ptr element;
        if (!*appName && find(item, L"App", IUIElement, element) >= 0)
            call(element, 22, 1);
        if (!*preview && find(item, L"Preview", IUIElement, element) >= 0)
            call(element, 22, 1);
    }
    return call(vector, 13, item.p);
}
static int activeList() {
    if (screen == Results)
        return 3;
    if (boot::basic)
        return basicTab;
    Ptr pivot;
    int i = 0;
    if (control(names[Pivot], IPivot, pivot) >= 0)
        call(pivot, 12, &i);
    return i < 0 || i > 2 ? 0 : i;
}
// The filtered rows keep mailbox order. Opening a message changes one color
// in All/Search, or removes one item from Unread. Reuse the original controls
// and their scroll position. A page expansion replaces the trailing "more".
static HR reuseRows(O* vector, int list, const int* next, int count) {
    int pos = 0;
    for (int old = 0; old < sizes[list]; old++) {
        const int idx = indexMap[list][old];
        if (pos == count || next[pos] != idx) {
            TRY(call(vector, 12, pos)); // IVector.RemoveAt
            continue;
        }
        if (idx >= 0 && list != 2 && marked[list][old] != read(shown.items[idx].seq)) {
            Ptr row, title;
            O* brush = marked[list][old] ? accent : normalTitle;
            if (!brush)
                return Absent;
            TRY(call(vector, 6, pos, row.out()));
            TRY(find(row, L"Title", ITextBlock, title));
            TRY(call(title, 19, brush));
        }
        pos++;
    }
    for (; pos < count; pos++)
        TRY(appendRow(vector, list, next[pos]));
    return 0;
}
static HR drawList(int list, int budget = 0) {
    const W* name = names[All + list];
    Ptr items, collection, vector, selector;
    TRY(control(name, IItemsControl, items));
    TRY(qi(items, ISelector, selector));
    TRY(call(selector, 7, -1));
    TRY(call(items, 8, collection.out()));
    TRY(qi(collection, ItemsVector, vector));
    int next[MaxRows + 1], n = 0;
    for (int i = 0; i < shown.count; i++) {
        if (!included(list, i))
            continue;
        int k = n < limit[list] ? i : -1;
        next[n++] = k;
        if (k < 0)
            break;
    }
    const bool reuse = reusable[list] && !boot::basic;
    // Fill more than one Lumia viewport before the turn. Continue in small
    // batches afterward. Do not truncate an already populated list on Back.
    if (budget && !boot::basic) {
        if (reuse && sizes[list] > budget)
            budget = sizes[list];
        if (n > budget) {
            n = budget;
            fillList = list;
        }
    }
    reusable[list] = false;
    if (!reuse || reuseRows(vector, list, next, n) < 0) {
        sizes[list] = 0;
        TRY(call(vector, 15));
        for (int j = 0; j < n; j++)
            TRY(appendRow(vector, list, next[j]));
    }
    for (int j = 0; j < n; j++) {
        indexMap[list][j] = next[j];
        marked[list][j] = next[j] >= 0 && list != 2 && read(shown.items[next[j]].seq);
    }
    sizes[list] = n;
    reusable[list] = true;
    paintedList = list;
    show(empty[list], n == 0);
    return 0;
}
static void paint(int budget) {
    fillList = -1;
    if (screen != Hub && screen != Results)
        return;
    updating = true;
    HR rc = drawList(activeList(), budget);
    updating = false;
    if (rc < 0) {
        fillList = -1;
        notice = rc;
    }
    updateStatus();
}
static void choose(int list) {
    if ((list == 3 && screen != Results) || (list != 3 && screen != Hub))
        return;
    Ptr sel;
    int pos = -1;
    if (control(names[All + list], ISelector, sel) < 0 || call(sel, 6, &pos) < 0 || pos < 0 ||
        pos >= sizes[list])
        return;
    int i = indexMap[list][pos];
    motion::finish();
    call(sel, 7, -1);
    if (i < 0) {
        limit[list] += 32;
        paint();
        Ptr lc, ic, col, v, row;
        if (control(names[All + list], IListViewBase, lc) >= 0 && qi(lc, IItemsControl, ic) >= 0 &&
            call(ic, 8, col.out()) >= 0 && qi(col, ItemsVector, v) >= 0 &&
            call(v, 6, pos, row.out()) >= 0)
            call(lc, 27, row.p);
        return;
    }
    if (i >= shown.count)
        return;
    auto& m = shown.items[i];
    if (list == 2) {
        if (!same(scope, m.package))
            reusable[3] = false;
        copy(scope, m.package);
        filter[0] = 0;
        limit[3] = 32;
        text(L"ResultTitle", m.app);
        show(L"Query", false);
        display(Results);
        return;
    }
    selected = m.seq;
    parent = screen;
    saveMarks(selected, true);
    W stamp[48];
    clockText(stamp, m.at, true);
    text(L"Source", m.app, nullptr, true);
    text(L"Sent", stamp);
    text(L"Subject", m.title);
    show(L"Subject", *m.title);
    text(L"Body", m.body);
    text(L"Package", m.package);
    display(Reading);
}
static u32 shownReport;
static void syncSettings() {
    shownReport = live::reportVersion();
    updating = true;
    toggle(Automatic, schedule::active);
    bool allowed;
    HR access = bannerAccess(allowed);
    toggle(Banners, allowed);
    bool pendingTest = pendingBannerTest();
    enable(TestBanner, allowed && schedule::active && !schedule::pending && !pendingTest);
    text(L"BannerHint", access < 0          ? L"Cannot read this switch. Turn it on again to save."
                        : !allowed          ? L"Turn on notification banners to test."
                        : !schedule::active ? L"Turn on automatic sync to test."
                        : pendingTest
                            ? L"Test queued. Close Pocket Inbox and wait for the next background sync."
                            : L"Test on the next background sync, even with no new messages.");
    toggle(LiveTile, live::enabled());
    showFontChoice();
    toggle(Previews, live::previews());
    enable(Automatic, !schedule::pending && !thread);
    enable(Previews, switched(Banners) || switched(LiveTile));
    W s[760], t[48];
    wide(s, endpoint.ip);
    add(s, L":");
    number(s, endpoint.port);
    add(s, schedule::pending  ? L"\nRequesting access…"
           : schedule::active ? L"\nOne-minute timer registered"
                              : L"\nTimer stopped");
    add(s, L"\nLast background attempt   ");
    clockText(t, shown.lastBackground, true);
    add(s, t);
    add(s, L"\nLast sync   ");
    clockText(t, shown.lastOK, true);
    add(s, t);
    add(s, L"\nSaved on phone   ");
    number(s, shown.count);
    add(s, L" / 200");
    if (shown.missing) {
        add(s, L"\nExpired before sync   ");
        number(s, shown.missing);
    }
    add(s, L"\nBanner   ");
    W info[156] = {};
    u64 when = bannerReport(info, 156);
    if (access < 0) {
        W error[196];
        errorText(error, access);
        add(s, error);
    } else if (!allowed)
        add(s, L"Off in Pocket Inbox");
    else if (pendingTest)
        add(s, L"Test queued");
    else if (!when)
        add(s, L"Waiting for new messages");
    else {
        add(s, info);
        clockText(t, when, true);
        add(s, L" · ");
        add(s, t);
    }
    add(s, L"\nLive tile   ");
    if (!live::enabled())
        add(s, L"Off");
    else {
        W info[112] = {};
        HR infoRc = getSetting(L"tileResult.0317", info, 112);
        if (infoRc >= 0 && *info)
            add(s, info);
        else if (infoRc == (HR)0x8000000b)
            add(s, L"Waiting for update");
        else
            add(s, L"Status unavailable");
    }
    text(L"Stats", s);
    updating = false;
}
static bool back() {
    if (screen == Hub || screen == Welcome)
        return false;
    if (screen == Confirm)
        display(Settings, true);
    else
        display(screen == Reading ? parent : Hub, true);
    return true;
}
static void focusSearch() {
    if (!focusPending || screen != Results || *scope || motion::current.story)
        return;
    focusPending = false;
    Ptr c;
    u8 focused = 0;
    if (control(L"Query", IControl, c) >= 0)
        call(c, 46, 3, &focused);
}
// WorkItemHandler runs on the WinRT thread pool. The UI polls IAsyncInfo, so
// no native thread handle, blocking UI wait or cross-apartment XAML call is needed.
static HR run(O*, O*) {
    jobResult = runLocked(job);
    return 0;
}
static void* workTable[] = {FUNC(delegateQuery), FUNC(retain), FUNC(release), FUNC(run)};
static O workHandler = {workTable, &WorkItemHandler};
static HR queueWork() {
    Ptr pool;
    TRY(factory(L"Windows.System.Threading.ThreadPool", IThreadPoolStatics, pool));
    return call(pool, 6, &workHandler, &thread);
}
static void begin(Work w) {
    if (thread)
        return;
    job = w;
    jobResult = Bad;
    notice = queueWork();
    if (notice < 0 && !shown.paired)
        display(Welcome);
    enable(Refresh, !thread);
    enable(Connect, !thread);
    enable(Accept, !thread);
    enable(Options, !thread);
    updateStatus();
}
static W lastStatus[170];
static void finished() {
    if (boot::tracking)
        checkpoint(31, L"read mailbox result");
    call(thread, 2);
    thread = nullptr;
    enable(Refresh, true);
    enable(Connect, true);
    enable(Accept, true);
    enable(Options, true);
    if (jobResult < 0) {
        notice = jobResult;
        if (!shown.paired)
            display(Welcome);
        if (screen == Confirm) {
            display(Settings, true);
            return;
        }
        updateStatus();
        return;
    }
    bool first = !shown.paired;
    bool changed = first || shown.paired != staging.paired || shown.count != staging.count ||
                   job == Pair || job == Clear || job == Forget;
    if (!changed)
        for (int i = 0; i < shown.count; i++)
            if (shown.items[i].seq != staging.items[i].seq) {
                changed = true;
                break;
            }
    if (changed) {
        for (bool& valid : reusable)
            valid = false;
        shown = staging;
    } else {
        // Immutable message sequences have not changed. Avoid copying the
        // whole 200-message buffer for a timestamp-only poll.
        shown.more = staging.more;
        shown.lastOK = staging.lastOK;
        shown.lastBackground = staging.lastBackground;
        shown.missing = staging.missing;
        shown.error = staging.error;
    }
    notice = 0;
    getSetting(L"native.status", lastStatus, 170);
    if (job == Clear || job == Forget) {
        primeTile = badgePending = false;
        putSetting(L"read", L"[]");
        loadMarks();
        updating = true;
        for (int i = 0; i < 4; i++) {
            limit[i] = 32;
            drawList(i);
        }
        updating = false;
        filter[0] = scope[0] = 0;
        selected = 0;
        text(L"Subject", L"");
        text(L"Body", L"");
        text(L"Source", L"");
        text(L"Package", L"");
    }
    if (!shown.paired) {
        if (job == Forget) {
            schedule::last = schedule::stop();
            registrationChecked = false;
            putSetting(L"native.stopped", L"no");
        }
        display(Welcome, job == Forget);
        return;
    }
    if (boot::tracking)
        checkpoint(32, L"show inbox");
    const bool enterHub = first || job == Clear || job == Pair;
    if (enterHub) {
        Ptr code;
        if (control(L"Code", IPasswordBox, code) >= 0)
            call(code, 7, (H) nullptr);
    }
    if (!enterHub && screen == Settings)
        syncSettings();
    if (!enterHub && changed) {
        if (boot::tracking)
            checkpoint(33, L"notification rows");
        paint();
    }
    if (!registrationChecked) {
        registrationChecked = true;
        if (!yes(L"native.stopped") || job == Pair) {
            if (boot::tracking)
                checkpoint(34, L"background access");
            schedule::last = schedule::request();
            // Process an already granted request before animating the inbox.
            // A pending consent dialog still follows the regular tick path.
            schedule::tick();
        }
    }
    if (enterHub)
        display(Hub, job == Clear);
    else
        updateStatus();
}
static void tick() {
    if (phase != Phase::Live) {
        setupAfterActivation();
        return;
    }
    if (!ready)
        return;
    motion::check();
    // A completed sync can wait for the active turn. Network I/O, timeouts
    // and the separate one-minute worker continue running independently.
    if (motion::current.story)
        return;
    const bool idle = !boot::tracking && !schedule::pending && !thread && !searchPending;
    focusSearch();
    heading::checkLayout();
    if (thread) {
        Ptr info;
        u32 status = 0;
        HR rc = qi(thread, IAsyncInfo, info);
        if (rc >= 0)
            rc = call(info, 7, &status);
        if (rc < 0) {
            notice = rc;
            updateStatus();
            return;
        }
        if (status) {
            rc = call(thread, 8);
            if (rc < 0)
                jobResult = rc;
            finished();
            if (motion::current.story)
                return;
        }
    }
    if (schedule::pending) {
        if (boot::tracking && stage != 35)
            checkpoint(35, L"register timer");
        schedule::tick();
        if (!schedule::pending) {
            if (screen == Settings)
                syncSettings();
            updateStatus();
        }
    }
    if (boot::tracking && !thread && !schedule::pending) {
        if (startupTick)
            boot::complete();
        else {
            startupTick = true;
            checkpoint(36, L"final dispatch");
        }
    }
    if (screen == Settings && shownReport != live::reportVersion())
        syncSettings();
    const u32 t = GetTickCount();
    if (searchPending && (i32)(t - searchDue) >= 0) {
        searchPending = false;
        if (screen == Results)
            paint();
    }
    if (!thread && shown.paired && (refreshWhenDone || (i32)(t - checkAt) >= 0)) {
        checkAt = t + 10000;
        refreshWhenDone = false;
        W s[170];
        if (getSetting(L"native.status", s, 170) >= 0 && !same(s, lastStatus))
            begin(Read);
    }
    // Queue an immutable preview after navigation. No font layout or PNG
    // compression on the dispatcher, even when only the unread count changed.
    if (!boot::tracking && !thread && (primeTile || badgePending)) {
        if (live::schedule(shown, lastStatus))
            primeTile = badgePending = false;
    }
    if (fillList >= 0 && !searchPending && (screen == Hub || screen == Results)) {
        if (activeList() == fillList)
            paint(sizes[fillList] + 10);
        else
            fillList = -1;
    } else if (idle && !thread)
        motion::prepare();
}
// The window hosts a Border directly, so it spans the area behind the phone's
// status bar. Both the returned Rect and XAML's Thickness use logical pixels.
struct PhoneRect {
    float x, y, width, height;
};
struct Insets {
    double left, top, right, bottom;
};
static void fitStatusBar() {
    if (!host)
        return;
    Ptr factoryObject, bar;
    PhoneRect r = {};
    Insets pad = {0, 24, 0, 0};
    if (factory(L"Windows.UI.ViewManagement.StatusBar", IStatusBarStatics, factoryObject) >= 0 &&
        call(factoryObject, 6, bar.out()) >= 0 && call(bar, 15, &r) >= 0) {
        if (r.width > r.height && r.height > 0 && r.height <= 64 && r.y >= 0 && r.y <= 4)
            pad.top = r.y + r.height;
        else if (r.height > r.width && r.width > 0 && r.width <= 64)
            pad = r.x <= 1 ? Insets{r.width, 0, 0, 0} : Insets{0, 0, r.width, 0};
    }
    // Set absolute padding. Repeated visibility and resize events must not add it twice.
    call(host, 15, pad);
    heading::requestLayout();
}
static void dispatch(Action a, O* args) {
    if (a == Tick) {
        tick();
        return;
    }
    if (a == Loaded) {
        rootLoaded = true;
        return;
    }
    if (a == Resized) {
        motion::finish();
        fitStatusBar();
        return;
    }
    if (a == Back) {
        if ((thread && screen == Confirm) || back())
            call(args, 7, 1);
        return;
    }
    if (!ready || updating)
        return;
    // An explicit action can interrupt the transition. Events from the
    // non-interactive outgoing screen must not finish a new animation.
    if (motion::current.story && a <= TileFont)
        motion::finish();
    if (a >= TabAll && a <= TabApps && boot::basic && screen == Hub) {
        basicTab = a - TabAll;
        show(L"ViewAll", basicTab == 0);
        show(L"ViewUnread", basicTab == 1);
        show(L"ViewApps", basicTab == 2);
        paint();
        return;
    }
    if (a >= All && a <= Matches) {
        choose(a - All);
        return;
    }
    switch (a) {
    case Visible: {
        motion::finish();
        u8 visible = 0;
        if (call(window, 7, &visible) >= 0 && visible) {
            fitStatusBar();
            refreshWhenDone = true;
        }
        break;
    }
    case Pivot:
        if (screen == Hub) {
            if (motion::current.story && paintedList == activeList())
                break;
            motion::finish();
            paint(12);
        }
        break;
    case Query: {
        Ptr q;
        Str s;
        if (control(L"Query", ITextBox, q) >= 0 && call(q, 6, &s.h) >= 0) {
            if (same(filter, s.text()))
                break;
            copy(filter, s.text());
            reusable[3] = false;
            limit[3] = 32;
            searchDue = GetTickCount() + 170;
            searchPending = true;
        }
        break;
    }
    case Search: {
        if (*scope || *filter)
            reusable[3] = false;
        scope[0] = filter[0] = 0;
        limit[3] = 32;
        Ptr q;
        text(L"ResultTitle", L"search");
        show(L"Query", true);
        if (control(L"Query", ITextBox, q) >= 0)
            call(q, 7, (H) nullptr);
        // The software keyboard resizes the window. Delay focus until the
        // storyboard completes, otherwise that resize aborts the entrance.
        focusPending = true;
        display(Results);
        break;
    }
    case Connect: {
        if (thread)
            return;
        Ptr code;
        Str value;
        if (control(L"Code", IPasswordBox, code) >= 0 && call(code, 6, &value.h) >= 0) {
            copy(typedCode, value.text());
            begin(Pair);
        }
        break;
    }
    case Refresh:
        begin(Sync);
        break;
    case Options:
        if (!thread)
            display(Settings);
        break;
    case ReadAll:
        saveMarks(0, true, true);
        if (screen == Settings)
            display(Hub, true);
        else
            paint();
        break;
    case MarkUnread:
        saveMarks(selected, false);
        back();
        break;
    case TestBanner:
        if (screen == Settings && schedule::active && !schedule::pending && !pendingBannerTest()) {
            notice = requestBannerTest(true);
            syncSettings();
            updateStatus();
        }
        break;
    case Automatic:
        if (screen == Settings && !schedule::pending) {
            schedule::last = switched(a) ? schedule::request() : schedule::stop();
            if (!schedule::active && !schedule::pending)
                requestBannerTest(false);
            syncSettings();
            updateStatus();
        }
        break;
    case TileFont:
        if (screen == Settings) {
            int choice = fontChoice();
            // A selector can briefly report no selection. Ignore that
            // and delayed notifications for a value we already saved.
            if (choice < 0 || choice > 1 || (choice == 1) == live::localFont())
                break;
            notice = live::setLocalFont(choice == 1);
            if (notice >= 0 && live::enabled())
                primeTile = !live::schedule(shown, lastStatus);
            syncSettings();
            updateStatus();
        }
        break;
    case Banners:
    case LiveTile:
    case Previews:
        if (screen == Settings) {
            const bool on = switched(a);
            if (a == Banners) {
                // A delayed Toggled event after restoring the switch must not
                // cancel a queued test or erase the last worker report.
                bool saved;
                if (bannerAccess(saved) >= 0 && on == saved)
                    break;
            }
            const W* key = a == Banners ? L"quiet" : a == LiveTile ? L"tileOff" : L"countOnly";
            notice = putSetting(key, on ? L"no" : L"yes");
            if (notice >= 0 && a == Banners)
                resetBanner();
            if (notice >= 0 && a == LiveTile && on && !live::localFont())
                notice = live::retry();
            if (a != Banners) {
                // Remove previously displayed text immediately when hiding previews.
                if (!on)
                    live::clear();
                primeTile = notice >= 0 && live::enabled() && !live::schedule(shown, lastStatus);
            }
            syncSettings();
            updateStatus();
        }
        break;
    case Erase:
    case Remove:
        if (thread || schedule::pending)
            break;
        confirmation = a == Erase ? Clear : Forget;
        text(L"Question", a == Erase ? L"clear inbox?" : L"unpair phone?");
        text(L"Effect", a == Erase
                            ? L"Delete the saved notifications from this phone. Only new notifications "
                              L"will appear after the next sync."
                            : L"Stop automatic sync and delete the pairing and all notifications on "
                              L"this phone. You’ll need your Lumia code to reconnect.");
        display(Confirm);
        break;
    case Cancel:
        if (!thread)
            back();
        break;
    case Accept:
        if (screen == Confirm && !thread)
            begin(confirmation);
        break;
    default:
        break;
    }
}
// Delegates are IUnknown + Invoke, unlike the six-slot WinRT object base.
static HR delegateQuery(O* o, const Guid* g, O** out) {
    *out = nullptr;
    if (equal(g, Unknown) || equal(g, *o->iid) || equal(g, Agile)) {
        *out = o;
        return 0;
    }
    return (HR)0x80004002;
}
static HR invoke(O* o, O*, O* args) {
    dispatch((Action)o->action, args);
    return 0;
}
static void* events[] = {FUNC(delegateQuery), FUNC(retain), FUNC(release), FUNC(invoke)};
static O handlers[ActionCount];
static HR listen(O* c, int slot, Action action, const Guid& iid) {
    auto& h = handlers[action];
    h = {events, &iid, action};
    i64 token = 0;
    return call(c, slot, &h, &token);
}
static HR bind(Action action, const Guid& id, int slot, const Guid& iid) {
    checkpoint(100 + action, names[action]);
    Ptr c;
    TRY(control(names[action], id, c));
    return listen(c, slot, action, iid);
}
static HR setup() {
    Ptr root, view, x, buttons, templ;
    checkpoint(20, L"XAML reader");
    TRY(factory(L"Windows.UI.Xaml.Markup.XamlReader", IXamlReaderStatics, x));
    reader = x.p;
    call(reader, 1);
    Str home(boot::basic ? BasicXml : HomeXml);
    checkpoint(21, boot::basic ? L"tab list XAML" : L"inbox XAML");
    TRY(call(reader, 6, home.h, &page));
    if (!page)
        return Bad;
    if (!boot::basic) {
        Str row(ItemXml);
        checkpoint(22, L"notification template");
        TRY(call(reader, 6, row.h, templ.out()));
        TRY(call(templ, 0, &IDataTemplate, &itemTemplate));
        if (!itemTemplate)
            return Bad;
    }
    checkpoint(23, L"root loaded handler");
    TRY(qi(page, IFrameworkElement, root));
    TRY(listen(root, 43, Loaded, RoutedEventHandler));
    TRY(qi(page, IUIElement, view));
    checkpoint(25, L"accent color");
    Ptr brush, theme;
    u32 color = 0xf2bc00ff;
    if (create(L"Windows.UI.ViewManagement.UISettings", IUISettings, theme) >= 0) {
        // Phone accent, with the Win8 Highlight color for older implementations.
        u32 picked = 0;
        if (call(theme, 18, 1000, &picked) < 0 || !(picked & 255))
            call(theme, 18, 6, &picked);
        u32 luminance = 3 * ((picked >> 8) & 255) + 6 * ((picked >> 16) & 255) + (picked >> 24);
        if ((picked & 255) == 255 && luminance >= 720)
            color = picked;
    }
    if (create(L"Windows.UI.Xaml.Media.SolidColorBrush", ISolidColorBrush, brush) >= 0) {
        call(brush, 7, color);
        call(brush, 0, &IBrush, &accent);
    }
    for (int i = Refresh; i <= TestBanner; i++)
        TRY(bind((Action)i, IButtonBase, 14, RoutedEventHandler));
    for (int i = Automatic; i <= Previews; i++)
        TRY(bind((Action)i, IToggleSwitch, 21, RoutedEventHandler));
    if (boot::basic)
        TRY(bind(TileFont, IToggleSwitch, 21, RoutedEventHandler));
    else
        TRY(bind(TileFont, ISelector, 16, SelectionChangedEventHandler));
    for (int i = All; i <= Matches; i++)
        TRY(bind((Action)i, ISelector, 16, SelectionChangedEventHandler));
    TRY(bind(Query, ITextBox, 30, TextChangedEventHandler));
    if (!boot::basic) {
        TRY(bind(Pivot, IPivot, 18, SelectionChangedEventHandler));
        checkpoint(24, L"pivot title");
        heading::install(); // The original string title is sufficient on failure.
    } else {
        checkpoint(24, L"tab buttons");
        const W* tabs[] = {L"TabAll", L"TabUnread", L"TabApps"};
        for (int i = 0; i < 3; i++) {
            Ptr button;
            TRY(control(tabs[i], IButtonBase, button));
            TRY(listen(button, 14, (Action)(TabAll + i), RoutedEventHandler));
        }
    }
    checkpoint(26, L"Back button");
    TRY(factory(L"Windows.Phone.UI.Input.HardwareButtons", IHardwareButtonsStatics, buttons));
    TRY(listen(buttons, 6, Back, BackHandler));
    TRY(listen(window, 18, Visible, WindowVisibilityChangedEventHandler));
    listen(window, 16, Resized, WindowSizeChangedEventHandler);
    checkpoint(27, L"read markers");
    loadMarks();
    checkpoint(28, L"initial visibility");
    display(shown.paired ? Hub : Welcome);
    checkpoint(29, L"mount inbox grid");
    TRY(call(host, 17, view.p));
    checkpoint(50, L"wait for grid layout");
    return 0;
}
static HR basicWindow(const W* message) {
    Ptr label, view;
    TRY(create(L"Windows.UI.Xaml.Controls.TextBlock", ITextBlock, label));
    Str value(message);
    TRY(call(label, 27, value.h));
    TRY(qi(label, IUIElement, view));
    return host ? call(host, 17, view.p) : call(window, 9, view.p);
}
static void startupError(HR rc) {
    boot::report(rc);
    W summary[360] = L"\n  POCKET INBOX  0.3.17\n\n  Startup step ";
    number(summary, stage);
    add(summary, L"\n  ");
    add(summary, boot::current);
    add(summary, L"\n\n  Close and reopen for the report.");
    basicWindow(summary);
}
// One transition per dispatcher turn. The first local read has no worker,
// no network operation, no blocking lock wait, and no controls to mutate.
// All user-requested syncs and subsequent rereads still use the thread pool.
static HR advanceStartup() {
    switch (phase) {
    case Phase::ReadLocal: {
        HR rc = runLocked(Read, checkpoint);
        // A background HTTP request can hold sync.lock for up to 11 seconds.
        // Keep dispatching rather than sleeping while we wait for the lock.
        if (rc == Busy && ++busyTicks < 100) {
            if (busyTicks == 1)
                basicWindow(L"\n  POCKET INBOX\n\n  Waiting for sync…");
            return 0;
        }
        // Preserve the exact operation on error. A failed read does not imply
        // an unpaired phone and must never trigger a save.
        if (rc < 0)
            return rc;
        checkpoint(46, L"copy local snapshot");
        shown = staging;
        notice = 0;
        checkpoint(47, L"local status");
        getSetting(L"native.status", lastStatus, 170);
        checkAt = GetTickCount() + 10000;
        checkpoint(48, L"local snapshot ready");
        phase = Phase::CreatePage;
        break;
    }
    case Phase::CreatePage:
        TRY(setup());
        phase = Phase::Layout;
        break;
    case Phase::Layout:
        if (!rootLoaded) {
            if (++layoutTicks >= 40)
                return (HR)0x800705b4;
            return 0;
        }
        checkpoint(51, L"grid loaded");
        heading::checkLayout();
        phase = Phase::Draw;
        break;
    case Phase::Draw:
        if (shown.paired) {
            checkpoint(52, L"read visible list");
            int list = activeList();
            checkpoint(53, boot::basic ? L"plain rows" : L"template rows");
            TRY(drawList(list));
        }
        checkpoint(54, L"render first screen");
        phase = Phase::Register;
        break;
    case Phase::Register:
        checkpoint(55, L"activate controls");
        if (shown.paired) {
            registrationChecked = true;
            if (!yes(L"native.stopped")) {
                checkpoint(34, L"background access");
                schedule::last = schedule::request();
            }
        }
        ready = true;
        phase = Phase::Live;
        updateStatus();
        break;
    default:
        break;
    }
    return 0;
}
static void setupAfterActivation() {
    static bool inProgress;
    if (inProgress || phase == Phase::Error)
        return;
    inProgress = true;
    HR rc = advanceStartup();
    inProgress = false;
    if (rc < 0) {
        phase = Phase::Error;
        if (pulse)
            call(pulse, 12);
        startupError(rc);
    }
}
static HR firstWindow() {
    checkpoint(10, L"get window");
    Ptr f, timer, container, view;
    TRY(factory(L"Windows.UI.Xaml.Window", IWindowStatics, f));
    TRY(call(f, 6, &window));
    if (!window)
        return Bad;
    // The root of Window.Content never changes. Only Border.Child changes.
    checkpoint(11, L"window host");
    TRY(create(L"Windows.UI.Xaml.Controls.Border", IBorder, container));
    host = container.p;
    call(host, 1);
    TRY(qi(host, IUIElement, view));
    checkpoint(12, L"opening text");
    TRY(basicWindow(L"\n  POCKET INBOX\n\n  Opening inbox…"));
    TRY(call(window, 9, view.p));
    checkpoint(13, L"dispatcher");
    TRY(create(L"Windows.UI.Xaml.DispatcherTimer", IDispatcherTimer, timer));
    pulse = timer.p;
    call(pulse, 1);
    TRY(call(pulse, 7, (i64)1500000));
    TRY(listen(pulse, 9, Tick, TickHandler));
    checkpoint(14, L"activate window");
    TRY(call(window, 20));
    checkpoint(16, L"status bar spacing");
    fitStatusBar();
    checkpoint(15, L"first dispatcher tick");
    phase = Phase::ReadLocal;
    return call(pulse, 11);
}
static HR launch(O*, O*) {
    if (window) {
        refreshWhenDone = true;
        return call(window, 20);
    }
    HR rc = firstWindow();
    if (rc < 0) {
        boot::report(rc);
        if (window) {
            startupError(rc);
            return call(window, 20);
        }
    }
    return rc;
}

// Supply the same metadata-provider contract as the phone XAML project.
// All UI objects are built-in types. There are no custom XAML types or namespaces.
static O outer;
static HR appQuery(O*, const Guid*, O**);
static HR className(O*, H* out) {
    return stringValue(L"PocketInbox.App", out);
}
struct TypeName {
    H name;
    int kind;
};
static HR typeById(O*, TypeName, O** out) {
    *out = nullptr;
    return 0;
}
static HR typeByName(O*, H, O** out) {
    *out = nullptr;
    return 0;
}
static HR namespaces(O*, u32* count, void** out) {
    *count = 0;
    *out = nullptr;
    return 0;
}
static void* metaTable[] = {FUNC(appQuery), FUNC(retain),     FUNC(release),
                            FUNC(iids),     FUNC(className),  FUNC(trust),
                            FUNC(typeById), FUNC(typeByName), FUNC(namespaces)};
static O metadata = {metaTable, &IXamlMetadataProvider};
static HR appQuery(O*, const Guid* g, O** out) {
    if (equal(g, Unknown) || equal(g, Inspectable) || equal(g, IApplicationOverrides)) {
        *out = &outer;
        return 0;
    }
    if (equal(g, IXamlMetadataProvider)) {
        *out = &metadata;
        return 0;
    }
    *out = nullptr;
    // The inner, non-delegating object may call back during XAML composition.
    // Never forward the same query indefinitely.
    static bool forwarding;
    if (!inner || forwarding)
        return (HR)0x80004002;
    forwarding = true;
    HR rc = call(inner, 0, g, out);
    forwarding = false;
    return rc;
}
static HR windowCreated(O*, O*) {
    if (boot::tracking)
        checkpoint(7, L"window created");
    return 0;
}
static HR unhandled(O*, O*, O* args) {
    HR code = (HR)0x80004005;
    if (args)
        call(args, 6, &code);
    boot::report(code, true);
    return 0;
}
static void* errorTable[] = {FUNC(delegateQuery), FUNC(retain), FUNC(release), FUNC(unhandled)};
static O errorHandler = {errorTable, &UnhandledExceptionEventHandler};
// Avoid re-dispatch through a composed base override, especially OnWindowCreated.
static void* overrides[] = {FUNC(appQuery),     FUNC(retain),       FUNC(release),
                            FUNC(iids),         FUNC(className),    FUNC(trust),
                            FUNC(launch),       FUNC(launch),       FUNC(boot::ignore),
                            FUNC(boot::ignore), FUNC(boot::ignore), FUNC(boot::ignore),
                            FUNC(boot::ignore), FUNC(boot::ignore), FUNC(windowCreated)};
static HR initializeApp() {
    Ptr f;
    checkpoint(3, L"application factory");
    TRY(factory(L"Windows.UI.Xaml.Application", IApplicationFactory, f));
    outer = {overrides, &IApplicationOverrides};
    checkpoint(4, L"compose application");
    TRY(call(f, 6, &outer, &inner, &app));
    if (!inner || !app)
        return Bad;
    checkpoint(5, L"application theme");
    i64 token = 0;
    call(app, 11, &errorHandler, &token);
    call(app, 10, 1);
    checkpoint(6, L"launch callback");
    return 0;
}
static HR initialize(O*, O*) {
    HR rc = initializeApp();
    if (rc < 0)
        boot::report(rc);
    return rc;
}
static void* initTable[] = {FUNC(delegateQuery), FUNC(retain), FUNC(release), FUNC(initialize)};
static O init = {initTable, &ApplicationInitializationCallback};
static HR startup() {
    if (boot::interrupted())
        return boot::show();
    Ptr f;
    checkpoint(1, L"XAML runtime");
    HR rc = factory(L"Windows.UI.Xaml.Application", IApplicationStatics, f);
    if (rc >= 0) {
        checkpoint(2, L"start XAML");
        rc = call(f, 7, &init);
    }
    if (rc < 0)
        boot::report(rc);
    return rc;
}
extern "C" void start() {
    HR rc = RoInitialize(1);
    if (rc >= 0) {
        rc = startup();
        RoUninitialize();
    }
    ExitProcess((u32)rc);
}
