#include "abi.h"
static constexpr Guid Activation = {0x35, 0, 0, {0xc0, 0, 0, 0, 0, 0, 0, 0x46}};
static HR name(O*, H* out) {
    return stringValue(L"PocketInbox.Sync", out);
}
static HR run(O*, O*) {
    // Run is synchronous in the system task host. No outstanding work on return.
    HR rc = runLocked(Background);
    return rc == Busy ? 0 : rc;
}
#define BASE FUNC(query), FUNC(retain), FUNC(release), FUNC(iids), FUNC(name), FUNC(trust)
static void* taskMethods[] = {BASE, FUNC(run)};
static O task = {taskMethods, &IBackgroundTask};
static HR activate(O*, O** out) {
    *out = &task;
    return 0;
}
static void* serverMethods[] = {BASE, FUNC(activate)};
static O server = {serverMethods, &Activation};
extern "C" HR DllGetActivationFactory(H cls, O** out) {
    *out = nullptr;
    u32 n = 0;
    const W* s = WindowsGetStringRawBuffer(cls, &n);
    if (n != 16 || !same(s, L"PocketInbox.Sync"))
        return (HR)0x80040111;
    *out = &server;
    return 0;
}
extern "C" HR DllCanUnloadNow() {
    return 1;
}
