#pragma once
// Included by the foreground UI only. Windows drives every frame of the animation.
// Each navigation has a distinct Storyboard so a late Completed cannot stop a newer one.
namespace motion {
struct Run {
    O *story, *timeline, *leaving, *entering;
    i64 token;
    u32 started;
    bool subscribed, blocked, projectedOut, projectedIn;
};
static Run current;
static bool fadeOnly, disabled;
// One unused, unbound storyboard in each direction. Never replay a board
// that was subscribed or canceled, even if a user taps Back immediately.
static O* spare[2];
static bool skipPrepare;

static bool allowed() {
    if (disabled || boot::basic || !ready || !rootLoaded)
        return false;
    static O* settings;
    u8 enabled = 1;
    if (!settings) {
        Ptr instance;
        if (create(L"Windows.UI.ViewManagement.UISettings", IUISettings, instance) >= 0) {
            settings = instance.p;
            instance.p = nullptr;
        }
    }
    if (settings && call(settings, 12, &enabled) >= 0)
        return enabled != 0;
    return true;
}

static HR parse(bool reverse, bool turn, O** out) {
    Str markup(turn ? (reverse ? ReturnXml : ForwardXml) : FadeXml);
    return call(reader, 6, markup.h, out);
}
static void prepare() {
    if (current.story || disabled || fadeOnly || skipPrepare || boot::basic || (spare[0] && spare[1]))
        return;
    if (!allowed()) {
        skipPrepare = true; // Honor reduced motion without polling it on every idle tick.
        return;
    }
    // Prepare at most one direction on an otherwise idle dispatcher tick.
    const int i = spare[0] ? 1 : 0;
    if (parse(i != 0, true, &spare[i]) < 0)
        skipPrepare = true; // Retain normal on-demand creation and fade fallback.
}

static void releaseRef(O* p) {
    if (p)
        call(p, 2);
}
static O* take(Ptr& ref) {
    O* p = ref.p;
    ref.p = nullptr;
    return p;
}
static void finish() {
    Run r = current;
    current = {};
    if (r.subscribed)
        call(r.timeline, 19, r.token);
    // Hide the old view before Stop removes its animated opacity.
    if (r.leaving)
        call(r.leaving, 22, 1);
    if (r.story)
        call(r.story, 8);
    if (r.projectedOut)
        call(r.leaving, 16, (O*)nullptr);
    if (r.projectedIn)
        call(r.entering, 16, (O*)nullptr);
    if (r.blocked)
        call(r.leaving, 20, 1);
    releaseRef(r.timeline);
    releaseRef(r.story);
    releaseRef(r.leaving);
    releaseRef(r.entering);
}
static HR completed(O*, O* sender, O*) {
    if (sender && current.story) {
        Ptr a, b;
        if (qi(sender, Unknown, a) >= 0 && qi(current.story, Unknown, b) >= 0 && a.p == b.p) {
            finish();
            focusSearch();
        }
    }
    return 0;
}
static void* methods[] = {FUNC(delegateQuery), FUNC(retain), FUNC(release), FUNC(completed)};
// Timeline.Completed and DispatcherTimer.Tick both take EventHandler<Object>.
static O done = {methods, &TickHandler};
static void check() {
    // Leave time for the first render and a late Completed after the 300 ms turn.
    if (current.story && (u32)(GetTickCount() - current.started) > 900)
        finish();
}

static HR project(O* view, Ptr& plane, bool& attached) {
    Ptr previous, projection;
    TRY(call(view, 15, previous.out()));
    if (previous.p)
        return Bad; // Never displace a projection owned by the control.
    TRY(create(L"Windows.UI.Xaml.Media.PlaneProjection", IPlaneProjection, plane));
    TRY(call(plane, 19, 0.02)); // Hinge close to the left edge of the page.
    TRY(qi(plane, IProjection, projection));
    TRY(call(view, 16, projection.p));
    attached = true;
    return 0;
}

static HR attach(O* statics, O* tracks, u32 index, O* target) {
    Ptr track, object;
    TRY(call(tracks, 6, index, track.out()));
    TRY(qi(target, IDependencyObject, object));
    return call(statics, 12, track.p, object.p); // Storyboard.SetTarget
}
static HR play(Screen from, Screen to, bool reverse, bool turn) {
    Ptr object, board, clock, children, tracks, statics, outView, inView, outPlane, inPlane;
    if (turn && spare[reverse]) {
        object.p = spare[reverse];
        spare[reverse] = nullptr;
    } else {
        TRY(parse(reverse, turn, object.out()));
    }
    TRY(qi(object, IStoryboard, board));
    TRY(qi(board, ITimeline, clock));
    TRY(call(board, 6, children.out()));
    TRY(qi(children, TimelineVector, tracks));
    TRY(factory(L"Windows.UI.Xaml.Media.Animation.Storyboard", IStoryboardStatics, statics));
    TRY(control(screens[from], IUIElement, outView));
    TRY(control(screens[to], IUIElement, inView));
    TRY(attach(statics, tracks, 0, outView));
    TRY(attach(statics, tracks, 1, inView));
    Run& r = current;
    r.story = take(board);
    r.timeline = take(clock);
    r.leaving = take(outView);
    r.entering = take(inView);
    if (turn) {
        TRY(project(r.leaving, outPlane, r.projectedOut));
        TRY(project(r.entering, inPlane, r.projectedIn));
        TRY(attach(statics, tracks, 2, outPlane));
        TRY(attach(statics, tracks, 3, inPlane));
    }
    TRY(call(r.leaving, 20, 0));
    r.blocked = true;
    TRY(call(r.timeline, 18, &done, &r.token));
    r.subscribed = true;
    r.started = GetTickCount();
    return call(r.story, 9); // Begin
}
static void start(Screen from, Screen to, bool reverse) {
    if (!fadeOnly) {
        if (play(from, to, reverse, true) >= 0)
            return;
        finish();
        fadeOnly = true;
        for (O*& board : spare) {
            releaseRef(board);
            board = nullptr;
        }
        show(screens[from], true);
    }
    if (play(from, to, reverse, false) < 0) {
        finish();
        disabled = true;
        show(screens[from], false);
    }
}
} // namespace motion
