"""Optional Playwright check of packaged phone UI with a simulated WP adapter."""

import datetime as dt
import json
import os
import shutil
import subprocess as sp
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pair import credentials


def run(tmp):
    from playwright.sync_api import sync_playwright

    _, a, w = credentials("8.8.8.8")
    examples = [
        ("Mail", "Lab meeting", "Can we move our call to two?"),
        ("Signal", "Alex", "Train is here. See you in a bit."),
        ("Calendar", "Project review", "Tomorrow at 10:00 · Meeting room B"),
        ("Messages", "Lin", "下午好！ 🌊"),
        ("Books", "New arrival", "Collected stories"),
        ("Chat", "New message", '<img src=x onerror="alert(1)"> just text'),
    ]
    now = int(dt.datetime.now().timestamp() * 1000)
    events = [
        {
            "app": app,
            "title": t,
            "body": body,
            "package": "org.example." + app.lower(),
            "at": now - i * 360000,
        }
        for i, (app, t, body) in enumerate(examples)
    ]
    lines = "\n".join([a] + [json.dumps(m) for m in reversed(events)])
    sp.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-d",
            str(tmp),
            str(ROOT / "android/src/org/pocketbridge/sender/Wire.java"),
            str(ROOT / "tests/WireFixture.java"),
        ],
        check=True,
    )
    r = sp.run(
        ["java", "-cp", str(tmp), "org.pocketbridge.sender.WireFixture"],
        input=lines,
        capture_output=True,
        text=True,
        check=True,
    )
    sim = [dict(json.loads(b), seq=i + 1) for i, b in enumerate(r.stdout.splitlines())]
    with zipfile.ZipFile(
        os.environ.get("TEST_APPX", ROOT / "wp/build/PocketInbox.appx")
    ) as z:
        z.extractall(tmp)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path=os.getenv("CHROMIUM", shutil.which("chromium")),
            args=["--no-sandbox"],
        )
        p = browser.new_page(
            viewport={"width": 384, "height": 640}, device_scale_factor=1
        )
        p.set_default_timeout(4000)
        p.add_init_script(path=ROOT / "tests/phone_mock.js")
        errors = []
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto((tmp / "default.html").as_uri())
        p.evaluate("items => window.simulated=items", sim)

        def shot(name):
            if os.getenv("SHOTS"):
                p.screenshot(path=str(Path(os.environ["SHOTS"]) / name) + ".png")

        port = p.evaluate("window.RelayEndpoint.port")
        expected = "8.8.8.8" + (":" + str(port) if port != 443 else "")
        if port != 443:
            assert p.locator("#destination").inner_text() == expected
        shot("welcome")
        p.locator("#code").fill("invalid")
        p.locator("#pair").click()
        assert "full Lumia" in p.locator("#warning").inner_text()
        p.locator("#code").fill(w)
        p.locator("#pair").click()
        p.wait_for_selector("#items button")
        assert p.evaluate("window.isRegistered()")
        assert (
            p.evaluate("window.lastUrl") == "https://" + expected + "/v1/events?after=0"
        )
        assert p.locator("#items button").count() == 6
        assert not p.locator("#items img").count()
        shot("inbox")
        p.locator("#items button").first.click()
        assert p.locator("#items .meta").count() == 1
        assert p.locator("#unread").inner_text() == "unread 5"
        p.locator("#unread").click()
        assert p.locator("#items button").count() == 5
        p.locator("#search").fill("下午")
        assert p.locator("#items button").count() == 1
        p.locator("#search").fill("")
        p.locator("#readAll").click()
        assert p.locator("#items button").count() == 0
        p.locator("#all").click()
        p.evaluate("window.offline=true")
        p.locator("#sync").click()
        assert p.locator("#items button").count() == 6
        assert "HTTPS failed" in p.locator("#warning").inner_text()
        p.evaluate("window.offline=false")
        p.locator("#sync").click()
        p.locator("#settings").click()
        assert expected in p.locator("#server").inner_text()
        shot("settings")
        assert p.locator("#toasts").is_checked() and p.locator("#previews").is_checked()
        p.locator("#previews").uncheck()
        assert p.evaluate("Bridge.settings.countOnly") == "yes"
        p.locator("#toasts").uncheck()
        assert p.evaluate("Bridge.settings.quiet") == "yes"
        assert p.locator("#previewOptions").is_hidden()
        p.locator("#back").click()
        p.locator("#settings").click()
        assert not p.locator("#toasts").is_checked()
        p.locator("#toasts").check()
        assert p.locator("#previewOptions").is_visible()
        assert not p.locator("#previews").is_checked()
        p.locator("#previews").check()
        assert p.evaluate("Bridge.settings.countOnly") == "no"
        assert p.evaluate("Bridge.settings.quiet") == "no"
        p.locator("#toggle").click()
        assert not p.evaluate("window.isRegistered()")
        p.locator("#toggle").click()
        assert p.evaluate("window.isRegistered()")
        p.locator("#clear").click()
        p.locator("#yes").click()
        p.locator("#sync").click()
        assert (
            p.locator("#items button").count() == 0
            and p.evaluate("window.dataOnDevice().cursor") == 6
        )
        p.locator("#settings").click()
        p.locator("#forget").click()
        p.locator("#yes").click()
        assert p.locator("#welcome").is_visible() and not p.evaluate(
            "window.isRegistered()"
        )
        assert not p.evaluate("window.dataOnDevice().pair")
        assert not errors and not p.evaluate("window.simulationError"), errors
        browser.close()
    print(
        "PASS: pairing, timer registration, inbox, banner and preview controls, search, unread, offline, clear, stop, forget"
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        run(Path(d))
