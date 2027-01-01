#include "data.h"
#define JSMN_STATIC
#define JSMN_STRICT
#define JSMN_PARENT_LINKS
#include "jsmn.h"

Display staging;
Endpoint endpoint;
W typedCode[200];
char disk[FileMax + 1], wire[PageMax + 1], serialized[FileMax + 1];
Store inbox;
static Message latest, decoded;
static char cleartext[8256];
static Row incoming[MaxBatch];
static jsmntok_t fields[1840], detail[80];
static bool ishex(const char* p, int n) {
    for (int i = 0; i < n; i++)
        if (hex(p[i]) < 0)
            return false;
    return !p[n];
}
static bool ipv4(const char* p) {
    for (int a = 0; a < 4; a++) {
        if (!digit(*p) || (*p == '0' && digit(p[1])))
            return false;
        int v = 0;
        while (digit(*p)) {
            v = v * 10 + *p++ - '0';
            if (v > 255)
                return false;
        }
        if (a < 3 && *p++ != '.')
            return false;
    }
    return !*p;
}
bool parseEndpoint(const char* s, Endpoint& e) {
    int n = 0;
    while ((digit(*s) || *s == '.') && n < 15)
        e.ip[n++] = *s++;
    e.ip[n] = 0;
    if (*s++ != ':' || !ipv4(e.ip) || !digit(*s))
        return false;
    e.port = 0;
    while (digit(*s)) {
        e.port = e.port * 10 + *s++ - '0';
        if (e.port > 65535)
            return false;
    }
    while (*s == '\r' || *s == '\n')
        ++s;
    return !*s && e.port >= 1024 && e.port != 8008;
}
bool parseLink(const W* s, const Endpoint& e, Link& l) {
    int n = 0, last = 0;
    while (*s) {
        int c = *s++;
        if (c == ' ' || c == '\t' || c == '\r' || c == '\n')
            continue;
        if (n >= 103 || c > 127 || !c)
            return false;
        if (c >= 'A' && c <= 'Z')
            c += 32;
        if (c == '/')
            last = n;
        l.code[n++] = (char)c;
    }
    l.code[n] = 0;
    if (n < 84 || l.code[0] != 'w' || l.code[1] != '/' || n != last + 9)
        return false;
    u32 crc = ~0u;
    for (int i = 0; i < last; i++) {
        crc ^= (u8)l.code[i];
        for (int j = 0; j < 8; j++)
            crc = (crc >> 1) ^ ((0u - (crc & 1u)) & 0xedb88320u);
    }
    crc = ~crc;
    for (int i = 0; i < 8; i++)
        if (hex(l.code[last + 1 + i]) != (int)((crc >> (28 - 4 * i)) & 15))
            return false;
    char tmp[104];
    copy(tmp, l.code);
    int z = 0;
    char* parts[5] = {tmp};
    for (int i = 0; i < n; i++)
        if (tmp[i] == '/') {
            if (z == 4)
                return false;
            tmp[i] = 0;
            parts[++z] = tmp + i + 1;
        }
    if (z != 4 || !same(parts[1], e.ip) || !ishex(parts[2], 32) || !ishex(parts[3], 32))
        return false;
    copy(l.ip, e.ip);
    copy(l.token, parts[2]);
    copy(l.key, parts[3]);
    l.port = e.port;
    return true;
}
struct Json {
    const char* s;
    jsmntok_t* t;
    int count;
    bool parse(const char* input, int n, jsmntok_t* buf, int cap) {
        s = input;
        t = buf;
        jsmn_parser p;
        jsmn_init(&p);
        count = jsmn_parse(&p, s, n, t, cap);
        return count > 0 && t[0].type == JSMN_OBJECT && t[count - 1].end <= t[0].end;
    }
    int next(int x) {
        int e = t[x++].end;
        while (x < count && t[x].start < e)
            ++x;
        return x;
    }
    int size(int x) { return t[x].end - t[x].start; }
    bool eq(int x, const char* a) {
        if (x < 0 || len(a) != size(x))
            return false;
        for (int i = 0; a[i]; i++)
            if (a[i] != s[t[x].start + i])
                return false;
        return true;
    }
    int get(int root, const char* key) {
        if (root < 0 || t[root].type != JSMN_OBJECT)
            return -1;
        for (int i = root + 1; i + 1 < count && t[i].start < t[root].end;) {
            if (t[i].type != JSMN_STRING || t[i].parent != root || t[i + 1].parent != i)
                return -1;
            if (eq(i, key))
                return i + 1;
            i = next(i + 1);
        }
        return -1;
    }
    bool integer(int r, const char* k, u64& v) {
        int x = get(r, k);
        if (x < 0 || t[x].type != JSMN_PRIMITIVE || size(x) < 1 || size(x) > 16)
            return false;
        v = 0;
        for (int i = t[x].start; i < t[x].end; i++) {
            if (!digit(s[i]))
                return false;
            v = v * 10 + (s[i] - '0');
        }
        return v < 9007199254740992ULL;
    }
    template <int N> bool str(int r, const char* k, char (&out)[N]) {
        int x = get(r, k);
        if (x < 0 || t[x].type != JSMN_STRING || size(x) >= N)
            return false;
        for (int i = 0; i < size(x); i++)
            out[i] = s[t[x].start + i];
        out[size(x)] = 0;
        return true;
    }
    template <int N> bool text(const char* key, W (&out)[N]) {
        int x = get(0, key);
        if (x < 0 || t[x].type != JSMN_STRING)
            return false;
        int n = 0, end = t[x].end;
        for (int i = t[x].start; i < end;) {
            u32 c = (u8)s[i++];
            if (c == '\\') {
                if (i >= end)
                    return false;
                c = s[i++];
                if (c == 'u') {
                    c = 0;
                    for (int j = 0; j < 4; j++) {
                        if (i >= end || hex(s[i]) < 0)
                            return false;
                        c = c * 16 + hex(s[i++]);
                    }
                } else if (c == 'n')
                    c = 10;
                else if (c == 'r')
                    c = 13;
                else if (c == 't' || c == 'b' || c == 'f')
                    c = 32;
            } else if (c >= 128) {
                if (c < 194 || c > 244)
                    return false;
                int rem = c < 224 ? 1 : c < 240 ? 2 : 3;
                u32 min = rem == 1 ? 128 : rem == 2 ? 2048 : 65536;
                c &= 127u >> (rem + 1);
                while (rem--) {
                    if (i >= end || ((u8)s[i] & 192) != 128)
                        return false;
                    c = (c << 6) | (s[i++] & 63);
                }
                if (c < min || c > 0x10ffff || (c >= 0xd800 && c <= 0xdfff))
                    return false;
            }
            if (c < 32 && c != 10 && c != 13)
                c = 32;
            if (c > 0xffff) {
                if (n + 2 >= N)
                    break;
                c -= 65536;
                out[n++] = (W)(0xd800 + (c >> 10));
                out[n++] = (W)(0xdc00 + (c & 1023));
            } else if (n + 1 < N)
                out[n++] = (W)c;
            else
                break;
        }
        for (int i = 0; i < n; i++)
            if (out[i] >= 0xd800 && out[i] <= 0xdfff) {
                if (out[i] <= 0xdbff && i + 1 < n && out[i + 1] >= 0xdc00 && out[i + 1] <= 0xdfff)
                    i++;
                else
                    out[i] = 0xfffd;
            }
        out[n] = 0;
        return true;
    }
    bool row(int i, Row& r) {
        int b = get(i, "box");
        if (!integer(i, "seq", r.seq) || !str(i, "id", r.id) || !ishex(r.id, 32) || b < 0 ||
            t[b].type != JSMN_STRING)
            return false;
        r.box = s + t[b].start;
        r.size = size(b);
        if (r.size < 40 || r.size > 10924 || r.size % 4)
            return false;
        for (int j = 0; j < r.size; j++) {
            char c = r.box[j];
            if (!digit(c) && !(c >= 'A' && c <= 'Z') && !(c >= 'a' && c <= 'z') && c != '/' &&
                c != '+' && !(c == '=' && j >= r.size - 2))
                return false;
        }
        return true;
    }
    bool more(bool& v) {
        int x = get(0, "more");
        if (x < 0 || t[x].type != JSMN_PRIMITIVE)
            return false;
        v = eq(x, "true");
        return v || eq(x, "false");
    }
};
bool parseStore(const char* s, int n, const Endpoint& e, Store& m) {
    m = Store{};
    if (n == 0)
        return true;
    if (n >= 3 && (u8)s[0] == 239 && (u8)s[1] == 187 && (u8)s[2] == 191) {
        s += 3;
        n -= 3;
    }
    Json j;
    u64 version;
    char code[104];
    W tmp[104];
    if (!j.parse(s, n, fields, 1840) || !j.integer(0, "version", version) || version != 1 ||
        !j.integer(0, "cursor", m.cursor) || !j.str(0, "pair", code) || !j.str(0, "stream", m.stream) ||
        (m.stream[0] && !ishex(m.stream, 24)) || !j.more(m.more))
        return false;
    if (*code) {
        wide(tmp, code);
        if (!parseLink(tmp, e, m.link))
            return false;
    }
    j.integer(0, "missing", m.missing);
    j.integer(0, "clipped", m.clipped);
    j.integer(0, "lastOK", m.lastOK);
    j.integer(0, "lastAttempt", m.lastAttempt);
    j.integer(0, "lastBackground", m.lastBackground);
    int a = j.get(0, "items");
    if (a < 0 || fields[a].type != JSMN_ARRAY)
        return false;
    for (int i = a + 1; i < j.count && fields[i].start < fields[a].end; i = j.next(i)) {
        if (m.count >= MaxRows || !j.row(i, m.row[m.count]) || m.row[m.count].seq > m.cursor)
            return false;
        m.count++;
    }
    return m.link.code[0] || (!m.count && !m.cursor);
}
bool decodeRow(const Link& key, const Row& r, Message& msg) {
    int n = 0;
    if (!decrypt(key, r, cleartext, sizeof cleartext - 1, n) || n <= 0 || n >= (int)sizeof cleartext)
        return false;
    cleartext[n] = 0;
    Json j;
    msg.seq = r.seq;
    bool ok = j.parse(cleartext, n, detail, 80) && j.text("app", msg.app) &&
              j.text("package", msg.package) && j.text("title", msg.title) &&
              j.text("body", msg.body) && j.integer(0, "at", msg.at) && msg.at > 0 &&
              msg.at < 8640000000000000ULL;
    for (volatile char* q = cleartext; q < cleartext + n; ++q)
        *q = 0;
    return ok;
}
HR merge(Store& m, const char* s, int n, Message& last, int& added) {
    added = 0;
    Json j;
    char stream[25];
    bool more = false;
    u64 floor;
    if (!j.parse(s, n, fields, 1840) || !j.str(0, "stream", stream) || !ishex(stream, 24) ||
        !j.more(more) || !j.integer(0, "floor", floor))
        return Bad;
    if (m.stream[0] && !same(stream, m.stream))
        return OldStream;
    u64 seq = m.cursor < floor ? floor : m.cursor, lost = seq - m.cursor;
    int a = j.get(0, "items");
    if (a < 0 || fields[a].type != JSMN_ARRAY || fields[a].size > MaxBatch ||
        (more && fields[a].size != 32))
        return Bad;
    int k = 0;
    for (int i = a + 1; i < j.count && fields[i].start < fields[a].end; i = j.next(i)) {
        if (k >= MaxBatch)
            return Bad;
        Row& r = incoming[k];
        if (!j.row(i, r) || r.seq != ++seq)
            return Bad;
        if (!decodeRow(m.link, r, decoded))
            return Auth;
        bool duplicate = false;
        for (int q = 0; q < m.count; ++q)
            if (same(m.row[q].id, r.id))
                duplicate = true;
        for (int q = 0; q < k; ++q)
            if (same(incoming[q].id, r.id))
                duplicate = true;
        if (!duplicate) {
            last = decoded;
            k++;
        }
    }
    int total = m.count + k;
    if (total > MaxRows) {
        m.clipped += total - MaxRows;
        total = MaxRows;
    }
    for (int i = total - 1; i >= k; --i)
        m.row[i] = m.row[i - k];
    for (int i = 0; i < k; i++)
        m.row[i] = incoming[k - 1 - i];
    m.count = total;
    m.missing += lost;
    m.cursor = seq;
    m.more = more;
    copy(m.stream, stream);
    added = k;
    return 0;
}
struct Writer {
    char* p;
    int left;
    void append(const char* s, int n) {
        if (left <= n) {
            left = -1;
            return;
        }
        for (int i = 0; i < n; i++)
            *p++ = s[i];
        left -= n;
    }
    void str(const char* s) { append(s, len(s)); }
    void val(u64 n) {
        char v[24];
        num(v, n);
        str(v);
    }
};
int serialize(const Store& m, char* out, int cap) {
    // Every interpolated string is either fixed, a validated pairing code, hex or base64.
    Writer w = {out, cap};
    w.str("{\"version\":1,\"pair\":\"");
    w.str(m.link.code);
    w.str("\",\"stream\":\"");
    w.str(m.stream);
    w.str("\",\"cursor\":");
    w.val(m.cursor);
    w.str(",\"items\":[");
    for (int i = 0; i < m.count; i++) {
        const Row& r = m.row[i];
        if (i)
            w.str(",");
        w.str("{\"seq\":");
        w.val(r.seq);
        w.str(",\"id\":\"");
        w.str(r.id);
        w.str("\",\"box\":\"");
        w.append(r.box, r.size);
        w.str("\"}");
    }
    w.str("],\"missing\":");
    w.val(m.missing);
    w.str(",\"clipped\":");
    w.val(m.clipped);
    w.str(",\"lastOK\":");
    w.val(m.lastOK);
    w.str(",\"lastAttempt\":");
    w.val(m.lastAttempt);
    w.str(",\"lastBackground\":");
    w.val(m.lastBackground);
    w.str(",\"error\":\"\",\"more\":");
    w.str(m.more ? "true}" : "false}");
    if (w.left < 1)
        return -1;
    *w.p = 0;
    return cap - w.left;
}
static HR save() {
    int n = serialize(inbox, serialized, FileMax);
    return n > 0 ? commit(serialized, n) : Bad;
}
void restoreStatus(Store&, HR&);
HR runJob(Work w, LaunchStep step) {
    int n = 0;
    HR rc;
    if (step)
        step(41, L"read relay profile");
    if (!loadEndpoint(endpoint))
        return (HR)0x8004f012;
    if (step)
        step(42, L"read saved file");
    if ((rc = loadDisk(disk, FileMax, n)) < 0)
        return rc;
    if (step)
        step(43, L"parse mailbox");
    if (!parseStore(disk, n, endpoint, inbox))
        return (HR)0x8004f013;
    HR status = 0;
    if (step)
        step(44, L"read sync status");
    restoreStatus(inbox, status);
    if (w == Forget || w == Clear) {
        if (w == Forget)
            inbox = Store{};
        else {
            inbox.count = 0;
            inbox.missing = 0;
            inbox.clipped = 0;
        }
        if ((rc = save()) < 0)
            return rc;
        status = 0;
        setStatus(inbox, 0);
        resetBanner();
        live::clear();
    }
    if (w == Pair) {
        if (inbox.link.code[0] || !parseLink(typedCode, endpoint, inbox.link))
            return (HR)0x8004f014;
        if ((rc = save()) < 0)
            return rc;
    }
    bool paired = *inbox.link.code != 0;
    if (paired && (w == Sync || w == Background || w == Pair)) {
        inbox.lastAttempt = now();
        if (w == Background)
            inbox.lastBackground = inbox.lastAttempt;
        int added = 0;
        u64 before = inbox.cursor;
        bool stream = *inbox.stream != 0, more = inbox.more;
        status = network(inbox.link, before, wire, PageMax, n);
        if (status >= 0)
            status = merge(inbox, wire, n, latest, added);
        if (status >= 0) {
            inbox.lastOK = now();
            if (before != inbox.cursor || !stream || more != inbox.more) {
                if ((rc = save()) < 0)
                    return rc;
            }
        }
        setStatus(inbox, status);
        if (w == Background)
            notify(latest, status >= 0 ? added : 0);
        if (w == Background && status >= 0) {
            // Refresh the clock on a successful empty page too. The shell
            // receives only committed, authenticated mailbox entries.
            live::background(inbox);
        }
    }
    if (w == Background)
        return status;
    for (int i = inbox.count; i < staging.count; ++i)
        staging.items[i] = Message{};
    staging.paired = paired;
    staging.error = status;
    staging.count = inbox.count;
    staging.more = inbox.more;
    staging.lastOK = inbox.lastOK;
    staging.lastBackground = inbox.lastBackground;
    staging.missing = inbox.missing;
    if (step)
        step(45, L"decrypt cached messages");
    for (int i = 0; i < inbox.count; i++) {
        if (!decodeRow(inbox.link, inbox.row[i], staging.items[i]))
            return Auth;
    }
    if (paired && (w == Sync || w == Pair) && status >= 0)
        live::refresh(staging);
    return 0;
}
void escape(W* target, int cap, const W* s, int limit) {
    int n = len(target);
    while (s && *s && limit-- > 0 && n + 9 < cap) {
        W ch = *s++;
        if (ch >= 0xd800 && ch <= 0xdbff) {
            if (!limit || *s < 0xdc00 || *s > 0xdfff)
                break;
            target[n++] = ch;
            target[n++] = *s++;
            limit--;
            continue;
        }
        if ((ch >= 0xdc00 && ch <= 0xdfff) || ch == 0x2028 || ch == 0x2029)
            ch = ' ';
        const W* entity = ch == '&' ? L"&amp;" : ch == '<' ? L"&lt;" : ch == '>' ? L"&gt;" : nullptr;
        if (entity)
            while (*entity)
                target[n++] = *entity++;
        else
            target[n++] = (ch < 32 || ch >= 0xfffe) ? ' ' : ch;
    }
    target[n] = 0;
}
void banner(const Message& m, int count, bool hidden, W* out, int cap) {
    W a[400] = {}, b[1000] = {};
    if (hidden) {
        copy(a, L"Pocket Inbox");
        number(b, count);
        add(b, count > 1 ? L" new notifications" : L" new notification");
    } else {
        if (count > 1) {
            number(a, count);
            add(a, L" new \u00b7 ");
        }
        escape(a, 400, m.app, 28);
        if (m.title[0] && m.body[0]) {
            add(a, L" \u00b7 ");
            escape(a, 400, m.title, 44);
        }
        escape(b, 1000, m.body[0] ? m.body : m.title, 160);
    }
    out[0] = 0;
    const W* parts[] = {L"<toast><visual><binding template=\"ToastText02\"><text id=\"1\">", a,
                        L"</text><text id=\"2\">", b, L"</text></binding></visual></toast>"};
    for (const W* s : parts) {
        int n = len(out);
        cp(out + n, cap - n, s);
    }
}
