#pragma once
#include "abi.h"

// The first screen on the next launch must be independent of XAML, the mailbox,
// HTTPS and task activation. Keep the last unfinished operation in LocalSettings.
// The only saved values are fixed operation names and optional HRESULTs.
namespace boot {
constexpr W key[] = L"PocketInbox.0317.Launch";
static W previous[150], current[150];
constexpr W modeKey[] = L"PocketInbox.0317.Basic";
static bool tracking, failed, basic, changedMode;
static O* coreWindow;

static void mark(const W* label) {
    if (!tracking || failed || same(current, label))
        return;
    copy(current, label);
    putSetting(key, current);
}
static void report(HR result, bool xamlEvent = false) {
    if (failed || !tracking)
        return;
    failed = true;
    if (xamlEvent)
        add(current, L"\nXAML exception");
    if (result < 0) {
        add(current, L"\n0x");
        for (int i = 7; i >= 0; i--) {
            W digit[2] = {L"0123456789ABCDEF"[((u32)result >> (4 * i)) & 15], 0};
            add(current, digit);
        }
    }
    putSetting(key, current);
}
static void complete() {
    if (!tracking || failed)
        return;
    tracking = false;
    putSetting(key, L"");
}
static HR className(O*, H* out) {
    return stringValue(L"PocketInbox.App", out);
}
static HR ignore(O*, O*) {
    return 0;
}
static HR setWindow(O*, O* w) {
    if (!w)
        return Bad;
    call(w, 1);
    if (coreWindow)
        call(coreWindow, 2);
    coreWindow = w;
    return 0;
}
static HR run(O*) {
    Ptr disp, dialogType, dialog, operation, info;
    TRY(call(coreWindow, 9, disp.out()));
    TRY(call(coreWindow, 18));
    TRY(call(disp, 7, 3));
    W message[392] = L"Previous launch stopped during\n";
    add(message, previous);
    if (changedMode)
        add(message,
            L"\n\nClose this report and open Pocket Inbox again for a simpler list with tabs.");
    else
        add(message, L"\n\nClose and reopen to retry. The recovery updater on your PC can restore the "
                     L"previous app.");
    Str s(message), title(L"Pocket Inbox 0.3.17");
    TRY(factory(L"Windows.UI.Popups.MessageDialog", IMessageDialogFactory, dialogType));
    TRY(call(dialogType, 7, s.h, title.h, dialog.out()));
    TRY(call(dialog, 15, operation.out()));
    TRY(qi(operation, IAsyncInfo, info));
    for (;;) {
        TRY(call(disp, 7, 3));
        u32 state = 0;
        TRY(call(info, 7, &state));
        if (state)
            break;
        Sleep(33);
    }
    return 0;
}
static HR stop(O*) {
    if (coreWindow)
        call(coreWindow, 2);
    coreWindow = nullptr;
    return 0;
}
static void* viewMethods[] = {FUNC(query),     FUNC(retain), FUNC(release), FUNC(iids),
                              FUNC(className), FUNC(trust),  FUNC(ignore),  FUNC(setWindow),
                              FUNC(ignore),    FUNC(run),    FUNC(stop)};
static O view = {viewMethods, &IFrameworkView};
static HR makeView(O*, O** out) {
    *out = &view;
    return 0;
}
static void* sourceMethods[] = {FUNC(query),     FUNC(retain), FUNC(release), FUNC(iids),
                                FUNC(className), FUNC(trust),  FUNC(makeView)};
static O source = {sourceMethods, &IFrameworkViewSource};
static bool interrupted() {
    basic = yes(modeKey);
    if (getSetting(key, previous, 150) >= 0 && *previous) {
        // Only switch layouts for an interruption during visual tree setup or rendering.
        int code = 0;
        for (int i = 0; i < 3 && digit(previous[i]); ++i)
            code = code * 10 + previous[i] - L'0';
        if (!basic &&
            ((code >= 20 && code <= 29) || (code >= 50 && code <= 55) || (code >= 100 && code < 130)))
            changedMode = putSetting(modeKey, L"yes") >= 0;
        // Consume once. If even the diagnostic view fails, do not trap the user in it.
        putSetting(key, L"");
        return true;
    }
    tracking = true;
    return false;
}
static HR show() {
    Ptr core;
    TRY(factory(L"Windows.ApplicationModel.Core.CoreApplication", ICoreApplication, core));
    return call(core, 13, &source);
}
} // namespace boot
