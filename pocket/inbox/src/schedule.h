#pragma once
#include "abi.h"
namespace schedule {
constexpr W taskName[] = L"PocketInboxNativeMinute";
constexpr W oldName[] = L"PocketBridgeMinute";
constexpr W entry[] = L"PocketInbox.Sync";
#define BG L"Windows.ApplicationModel.Background."
static O* pending;
static bool active;
static HR last;
static HR lookup(Ptr& item, Ptr& old) {
    Ptr f, map, iterable, it;
    u8 current = 0;
    TRY(factory(BG L"BackgroundTaskRegistration", IBackgroundTaskRegistrationStatics, f));
    TRY(call(f, 6, map.out()));
    TRY(qi(map, TaskIterable, iterable));
    TRY(call(iterable, 6, it.out()));
    TRY(call(it, 7, &current));
    while (current) {
        Ptr pair, reg;
        Str name;
        TRY(call(it, 6, pair.out()));
        TRY(call(pair, 7, reg.out()));
        TRY(call(reg, 7, &name.h));
        if (same(name.text(), taskName))
            TRY(qi(reg, IBackgroundTaskRegistration, item));
        if (same(name.text(), oldName))
            TRY(qi(reg, IBackgroundTaskRegistration, old));
        TRY(call(it, 8, &current));
    }
    active = item.p != nullptr;
    return 0;
}
static HR start() {
    Ptr item, old;
    TRY(lookup(item, old));
    if (!item.p) {
        Ptr test, builder, tf, timer, trigger;
        // Verify that the in-process class is resolvable before replacing the JS task.
        TRY(create(entry, IBackgroundTask, test));
        TRY(create(BG L"BackgroundTaskBuilder", IBackgroundTaskBuilder, builder));
        Str name(taskName), cls(entry);
        TRY(call(builder, 10, name.h));
        TRY(call(builder, 6, cls.h));
        TRY(factory(BG L"TimeTrigger", ITimeTriggerFactory, tf));
        TRY(call(tf, 6, 1, 0, timer.out()));
        TRY(qi(timer, IBackgroundTrigger, trigger));
        TRY(call(builder, 8, trigger.p));
        TRY(call(builder, 12, item.out()));
        active = true;
    }
    if (old.p)
        TRY(call(old, 12, 0));
    return putSetting(L"native.stopped", L"no");
}
static HR request() {
    if (pending)
        return 0;
    Ptr item, old, f;
    TRY(lookup(item, old));
    if (item.p)
        return start();
    TRY(factory(BG L"BackgroundExecutionManager", IBackgroundExecutionManagerStatics, f));
    return call(f, 6, &pending);
}
static HR complete() {
    Ptr info;
    u32 state = 0, access = 0;
    TRY(qi(pending, IAsyncInfo, info));
    TRY(call(info, 7, &state));
    if (!state)
        return 1;
    TRY(call(pending, 8, &access));
    if (access == 3 || access >= 6)
        return Denied;
    return start();
}
static void tick() {
    if (!pending)
        return;
    HR r = complete();
    if (r == 1)
        return;
    call(pending, 2);
    pending = nullptr;
    last = r;
}
static HR stop() {
    if (pending)
        return Busy;
    Ptr item, old;
    TRY(lookup(item, old));
    if (item.p) {
        TRY(call(item, 12, 0));
        active = false;
    }
    if (old.p)
        TRY(call(old, 12, 0));
    return putSetting(L"native.stopped", L"yes");
}
#undef BG
} // namespace schedule
