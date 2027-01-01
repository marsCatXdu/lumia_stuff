#pragma once
using u8 = unsigned char;
using u16 = unsigned short;
using u32 = unsigned int;
using i32 = int;
using u64 = unsigned long long;
using i64 = long long;
using W = wchar_t;
using HR = int;
constexpr HR Bad = (int)0x8007000d, Denied = (int)0x80070005, Busy = (int)0x80070020;
constexpr HR Auth = (int)0x80090006, OldStream = (int)0x8004f011, Absent = (int)0x80070002;
constexpr int MaxRows = 200, MaxBatch = 32, FileMax = 2270000, PageMax = 400000;
template <typename T> int len(const T* a) {
    int n = 0;
    if (a)
        while (a[n])
            ++n;
    return n;
}
template <typename T> bool same(const T* a, const T* b) {
    if (!a || !b)
        return a == b;
    while (*a && *a == *b) {
        ++a;
        ++b;
    }
    return *a == *b;
}
template <typename T> void cp(T* dst, int cap, const T* s) {
    int i = 0;
    while (i + 1 < cap && s && s[i]) {
        dst[i] = s[i];
        ++i;
    }
    dst[i] = 0;
}
template <typename T, int N> void copy(T (&dst)[N], const T* s) {
    cp(dst, N, s);
}
template <typename T, int N> void add(T (&dst)[N], const T* s) {
    int i = len(dst);
    cp(dst + i, N - i, s);
}
template <typename T> void num(T* dst, u64 v, int width = 0) {
    T r[24];
    int n = 0;
    do {
        u64 q = 0;
        u32 m = 0;
        for (int i = 63; i >= 0; i--) {
            m = m * 2 + ((v >> i) & 1);
            q <<= 1;
            if (m >= 10) {
                m -= 10;
                q |= 1;
            }
        }
        r[n++] = (T)('0' + m);
        v = q;
    } while (v || n < width);
    while (n)
        *dst++ = r[--n];
    *dst = 0;
}
template <typename T, int N> void number(T (&s)[N], u64 v, int width = 0) {
    T b[24];
    num(b, v, width);
    add(s, b);
}
inline bool digit(int x) {
    return x >= '0' && x <= '9';
}
inline int hex(int c) {
    if (digit(c))
        return c - '0';
    c |= 32;
    return c >= 'a' && c <= 'f' ? c - 87 : -1;
}
inline bool ascii(const W* in, char* out, int cap) {
    int i = 0;
    for (; in && in[i]; i++) {
        if (in[i] > 127 || i >= cap - 1)
            return false;
        out[i] = (char)in[i];
    }
    out[i] = 0;
    return true;
}
template <int N> void wide(W (&out)[N], const char* s) {
    int i = 0;
    while (i < N - 1 && s[i]) {
        out[i] = (u8)s[i];
        i++;
    }
    out[i] = 0;
}
struct Link {
    char ip[16], token[33], key[33], code[104];
    int port;
};
struct Row {
    u64 seq;
    char id[33];
    const char* box;
    int size;
};
struct Message {
    u64 seq, at;
    W app[210], package[261], title[240], body[1250];
};
struct Store {
    u64 cursor, missing, clipped, lastOK, lastAttempt, lastBackground;
    char stream[25];
    Link link;
    bool more;
    int count;
    Row row[MaxRows];
};
struct Endpoint {
    char ip[16];
    int port;
};
struct Display {
    bool paired, more;
    int count;
    u64 lastOK, lastBackground, missing;
    HR error;
    Message items[MaxRows];
};
enum Work { Read, Sync, Pair, Clear, Forget, Background };
extern Display staging;
extern Endpoint endpoint;
extern W typedCode[200];
extern char disk[FileMax + 1], wire[PageMax + 1], serialized[FileMax + 1];
extern Store inbox;
bool parseLink(const W*, const Endpoint&, Link&);
bool parseEndpoint(const char*, Endpoint&);
bool parseStore(const char*, int, const Endpoint&, Store&);
int serialize(const Store&, char*, int);
HR merge(Store&, const char*, int, Message&, int&);
bool decodeRow(const Link&, const Row&, Message&);
bool decrypt(const Link&, const Row&, char*, int, int&);
HR network(const Link&, u64, char*, int, int&);
u64 now();
HR loadDisk(char*, int, int&);
HR commit(const char*, int);
bool loadEndpoint(Endpoint&);
void notify(const Message&, int);
HR bannerAccess(bool&);
bool pendingBannerTest();
HR requestBannerTest(bool);
u64 bannerReport(W*, int);
void resetBanner();
namespace live {
bool enabled();
bool previews();
bool localFont();
HR setLocalFont(bool local);
u32 reportVersion();
HR retry();
void background(const Store&);
void refresh(const Display&);
void clear();
bool schedule(const Display&, const W* status);
} // namespace live
void setStatus(const Store&, HR);
using LaunchStep = void (*)(int, const W*);
HR runJob(Work, LaunchStep step = nullptr);
void banner(const Message&, int, bool, W*, int);
void escape(W*, int, const W*, int);
