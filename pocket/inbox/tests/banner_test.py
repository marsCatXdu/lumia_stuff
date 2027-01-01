"""Run the notification path in the packaged ARM client against shell fault cases."""

import json

TEST = "bannerTest.0317"
REPORT = "bannerResult.0317"


def exercise_banners(Machine, data):
    class Phone(Machine):
        issue = None
        block = 0
        reads = 0
        submissions = 0

        def dispatch(self, k, a, b, c, d, sp):
            kind = self.objects.get(a)
            if kind == "map" and k in (6, 8) and self.string(b) == "quiet":
                if k == 8 and self.issue == "noHasKey":
                    return 0x80004001
                if k == 6:
                    self.reads += 1
                    if self.issue == "null":
                        return self.put(c, 0)
                    if self.issue == "read":
                        return 0x80004003
            if (
                kind == "map"
                and k == 10
                and self.string(b) == TEST
                and self.issue == "cannotClear"
            ):
                return 0x80070005
            if kind == "notifier" and k == 8:
                if self.issue == "noSetting":
                    return 0x80004001
                return self.put(b, self.block)
            if kind == "notifier" and k == 6:
                self.submissions += 1
                if self.issue == "badPreview" and self.submissions == 1:
                    return 0x80070057
                if self.issue == "denied":
                    return 0x80070005
                if self.issue == "show":
                    return 0x80004005
            if (
                kind == "ToastNotificationManagerFactory"
                and k == 6
                and self.issue == "manager"
            ):
                return 0x80040154
            if kind == "ToastNotificationFactory" and k == 6 and self.issue == "create":
                return 0x80004005
            if (
                kind == "XmlDocument"
                and k == 6
                and self.string(b).startswith("<toast>")
                and self.issue == "brokenXml"
            ):
                return 0x8007000D
            if kind == "response" and k == 16 and self.issue == "offline":
                return self.put(b, 503)
            return super().dispatch(k, a, b, c, d, sp)

    for fault in ("null", "read", "noHasKey", "noSetting"):
        m = Phone()
        m.issue = fault
        assert m.background() == 0 and len(m.tiles) == len(m.toasts) == 1
        assert m.reads == int(fault == "noHasKey") and "你好 34" in m.toasts[0]
        result = m.settings[REPORT]
        assert "Submitted to Windows" in result and "Chat" not in result
        m.msg = data["pages"][2]
        assert (
            m.background() == 0 and m.settings[REPORT] == result and m.submissions == 1
        )
    print(
        "PASS ARM absent mute key, null and E_POINTER bypass, optional policy query and empty-poll retention"
    )
    for key, fault, reason in (
        ("yes", None, "Off in Pocket Inbox"),
        ("no", "null", "0x80004003"),
        ("no", "read", "0x80004003"),
        ("other", None, "0x8007000D"),
    ):
        m = Phone()
        m.settings["quiet"] = key
        m.issue = fault
        assert m.background() == 0 and len(m.tiles) == 1 and not m.toasts
        assert reason in m.settings[REPORT] and m.settings["quiet"] == key
    for block, reason in enumerate(
        (
            "Windows disabled this app",
            "Windows disabled notifications",
            "Blocked by policy",
            "no toast capability",
        ),
        1,
    ):
        m = Phone()
        m.block = block
        assert not m.background() and reason in m.settings[REPORT]
        assert m.submissions == 0 and m.orders == ["commit"] and len(m.tiles) == 1
    for fault, reason, calls in (
        ("denied", "Show failed 0x80070005", 1),
        ("show", "Show failed 0x80004005", 1),
        ("manager", "Create notifier 0x80040154", 0),
        ("create", "Create toast 0x80004005", 0),
        ("brokenXml", "Load XML 0x8007000D", 0),
    ):
        m = Phone()
        m.issue = fault
        assert not m.background() and reason in m.settings[REPORT] and not m.toasts
        assert m.submissions == calls and m.orders == ["commit"] and len(m.tiles) == 1
        assert json.loads(m.files["mailbox-v1.json"])["cursor"] == 35
    m = Phone()
    m.issue = "badPreview"
    assert not m.background() and m.submissions == 2 and len(m.toasts) == 1
    assert "3 new notifications" in m.toasts[0] and "Chat" not in str(m.toasts)
    assert "preview failed 0x80070057" in m.settings[REPORT]
    print(
        "PASS ARM mute, OS policy, setting and API errors, count fallback and no ambiguous retry"
    )
    ui = Phone(ui=True)
    ui.issue = "null"
    ui.launch()
    ui.event("Options")
    ui.completeMotion()
    assert ui.toggles["Banners"] and ui.reads == 0
    assert "Waiting for new messages" in dict(ui.calls)["Stats"]
    ui.event("TestBanner")
    assert "queued" in dict(ui.calls)["BannerHint"] and not ui.toasts
    # A delayed event from the initial switch layout must not cancel the test.
    ui.event("Banners")
    assert "quiet" not in ui.settings
    queued = ui.settings.copy()
    assert int(queued[TEST]) > 0
    empty = {**data["pages"][2], "items": [], "more": False}
    for fault in ("ok", "real", "offline", "cannotClear", "expired", "muted"):
        m = Phone()
        m.settings = queued.copy()
        m.issue = fault
        if fault != "real":
            m.msg = empty
            # Model an up-to-date inbox. A stale more=True flag legitimately
            # causes a metadata commit even when there are no new events.
            m.files["mailbox-v1.json"] = json.dumps(
                {**data["saved"], "more": False}
            ).encode()
        if fault == "expired":
            m.minute += 6
        if fault == "muted":
            m.settings["quiet"] = "yes"
        before = m.files["mailbox-v1.json"]
        rc = m.background()
        assert bool(rc) == (fault == "offline")
        if fault == "real":
            assert (
                m.orders == ["commit", "toast"]
                and "你好 34" in m.toasts[0]
                and "Test" not in m.settings[REPORT]
            )
        else:
            assert before == m.files["mailbox-v1.json"]
            if fault in ("expired", "muted", "cannotClear"):
                assert not m.toasts
                if fault == "cannotClear":
                    assert "Could not clear test" in m.settings[REPORT]
                continue
            assert (
                m.toasts == ["Pocket Inbox Background banner test"]
                and "Test · Submitted to Windows" in m.settings[REPORT]
            )
            if fault == "ok":
                check = Phone(ui=True)
                check.settings = m.settings.copy()
                check.launch()
                check.event("Options")
                assert "Test · Submitted to Windows" in dict(check.calls)["Stats"]
        assert m.settings[TEST] == "0"
        m.issue = None
        m.msg = empty
        assert not m.background() and len(m.toasts) == 1
    ui.issue = None
    ui.toggles["Banners"] = False
    ui.event("Banners")
    assert (
        ui.settings[TEST] == "0"
        and ui.settings["quiet"] == "yes"
        and not ui.toggles["Banners"]
    )
    ui.toggles["Banners"] = True
    ui.event("Banners")
    assert ui.settings["quiet"] == "no" and ui.toggles["Banners"]
    ui.event("TestBanner")
    ui.toggles["Automatic"] = False
    ui.event("Automatic")
    assert ui.settings[TEST] == "0"
    print(
        "PASS ARM one-shot test, offline, expiry, cancellation, normal message priority and status in Settings"
    )
