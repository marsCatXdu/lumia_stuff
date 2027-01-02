#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Local Linux display, touch, keys and screenshot control for the second QCDX console."""

import argparse
import fcntl
import json
import math
import os
import secrets
import sys
import time
from pathlib import Path

from wp import MODELS, folder, phone_pipe

KEYS = {"back": "esc", "start": "f2", "search": "f3", "power": "f12"}


class Panel:
    def __init__(self, run):
        profile = json.loads((run / "run.json").read_text())
        spec = MODELS[profile.get("panel", profile["model"])]
        self.width, self.height = spec["width"], spec["height"]
        self.run = run
        if not (run / "qemu.pid").is_file():
            raise RuntimeError("The VM is stopped. Start it with wp.py boot.")
        with (run / "lock").open("r") as active:
            try:
                fcntl.flock(active, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise RuntimeError("The VM is stopped. Start it with wp.py boot.")
        self.lock = (run / "control.lock").open("a")
        try:
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError("Close the other panel or wait for it to finish.") from None
        self.io = phone_pipe.Lines(run / "qmp")
        # QEMU's pipe remains connected across invocations. Negotiate if new.
        try:
            self.call("qmp_capabilities")
        except RuntimeError as exc:
            if "already complete" not in str(exc) and "has already been" not in str(exc):
                raise

    def close(self):
        self.io.close()
        self.lock.close()

    def reply(self):
        raw = self.io.readline()
        if not raw:
            raise EOFError("QMP closed")
        return json.loads(raw)

    def call(self, command, **kwargs):
        tag = secrets.token_hex(8)
        data = json.dumps(dict(execute=command, arguments=kwargs, id=tag))
        self.io.write((data + "\n").encode())
        while True:
            result = self.reply()
            if result.get("id") != tag:
                continue
            if "error" in result:
                raise RuntimeError(result["error"]["desc"])
            if "return" in result:
                return result["return"]

    def capture(self, name, primary=False):
        if not name.endswith(".png") or Path(name).name != name:
            raise ValueError("Expected a plain .png filename")
        display = {} if primary else {"device": "qcdx"}
        try:
            self.call("screendump", filename=name, format="png", **display)
        except RuntimeError as error:
            # QCDX is created on the first display-controller flush. UEFI uses VGA.
            if primary or "not bound to a QemuConsole" not in str(error):
                raise
            self.call("screendump", filename=name, format="png")
        return self.run / name

    def key(self, code, down):
        event = dict(type="key", data=dict(key=dict(type="qcode", data=code), down=down))
        self.call("input-send-event", events=[event])

    def touch(self, x, y, down=None):
        events = []
        for k, v, dimension in [("x", x, self.width), ("y", y, self.height)]:
            if not 0 <= v < dimension:
                raise ValueError(f"{k} coordinate outside panel")
            events.append(
                dict(type="abs", data=dict(axis=k, value=math.ceil(32767 * v / (dimension - 1))))
            )
        if down is not None:
            events.append(dict(type="btn", data=dict(button="left", down=down)))
        self.call("input-send-event", events=events)

    def gesture(self, coords, ms):
        if not 10 <= ms <= 10000:
            raise ValueError("Duration must be 10 to 10000 ms")
        a, b = coords[:2]
        self.touch(a, b)
        time.sleep(0.065)
        self.touch(a, b, True)
        try:
            if len(coords) == 2:
                time.sleep(ms / 1000)
            else:
                c, d = coords[2:]
                steps = max(4, round(ms * 0.03))
                for i in range(1, steps + 1):
                    time.sleep(ms / 1000 / steps)
                    self.touch(round(a + (c - a) * i / steps), round(b + (d - b) * i / steps))
        finally:
            self.call(
                "input-send-event", events=[dict(type="btn", data=dict(button="left", down=False))]
            )


def desktop(p):
    import tkinter as tk

    root = tk.Tk()
    root.title("WP8.1   /   " + p.run.name)
    root.configure(bg="#11161d")
    scale = 2 if root.winfo_screenheight() < p.height + 160 else 1
    w, h = p.width // scale, p.height // scale
    screen = tk.Canvas(root, width=w, height=h, highlightthickness=0, bg="black")
    screen.pack(fill="both", expand=True)
    slot = screen.create_image(0, 0, anchor="nw")
    bar = tk.Frame(root, bg="#11161d")
    bar.pack(fill="x")
    status = tk.StringVar(value="Connecting")
    tk.Label(root, textvariable=status, bg="#11161d", fg="#88cfef", pady=4).pack()
    held = set()

    def press(code, down):
        if down == (code in held):
            return
        p.key(code, down)
        (held.add if down else held.discard)(code)

    for i, (name, code) in enumerate(KEYS.items()):
        key = "Escape" if code == "esc" else code.upper()
        btn = tk.Label(bar, text=name.capitalize() + "  " + key, fg="white", bg="#172735", pady=12)
        btn.grid(row=0, column=i, sticky="ew", padx=1, pady=2)
        bar.columnconfigure(i, weight=1)
        btn.bind("<ButtonPress-1>", lambda e, k=code: press(k, True))
        btn.bind("<ButtonRelease-1>", lambda e, k=code: press(k, False))
        root.bind("<KeyPress-" + key + ">", lambda e, k=code: press(k, True))
        root.bind("<KeyRelease-" + key + ">", lambda e, k=code: press(k, False))

    def contact(e, down=None):
        x = max(0, min(w - 1, e.x))
        y = max(0, min(h - 1, e.y))
        p.touch(round(x * (p.width - 1) / (w - 1)), round(y * (p.height - 1) / (h - 1)), down)

    screen.bind("<ButtonPress-1>", lambda e: contact(e, True))
    screen.bind("<B1-Motion>", contact)
    screen.bind("<ButtonRelease-1>", lambda e: contact(e, False))

    def done():
        for code in list(held):
            press(code, False)
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", done)

    def update():
        try:
            path = p.capture(".panel.png")
            screen.live = tk.PhotoImage(file=str(path)).subsample(scale)
            screen.itemconfig(slot, image=screen.live)
            tip = "Close to end VM" if os.getenv("WP81_VIEW_OWNS_GUEST") else "VM stays on after close"
            status.set(f"{p.width} × {p.height}    •    Drag to swipe    •    {tip}")
            root.after(95, update)
        except (EOFError, OSError, RuntimeError, tk.TclError) as ex:
            status.set(str(ex))

    root.after(0, update)
    root.mainloop()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model", choices=MODELS)
    ap.add_argument("name")
    sub = ap.add_subparsers(dest="action", required=True)
    for act in ("view", "status", "quit", "pause", "resume"):
        sub.add_parser(act)
    shot = sub.add_parser("shot")
    shot.add_argument("filename", nargs="?", default="screen.png")
    shot.add_argument("--primary", action="store_true")
    key = sub.add_parser("key")
    key.add_argument("button", choices=KEYS)
    key.add_argument("--ms", type=int, default=160)
    for act, n, ms in [("tap", 2, 145), ("swipe", 4, 500)]:
        q = sub.add_parser(act)
        q.add_argument("coords", type=int, nargs=n)
        q.add_argument("--ms", type=int, default=ms)
    a = ap.parse_args()
    p = Panel(folder(a.model, a.name))
    try:
        if a.action == "view":
            desktop(p)
        elif a.action == "shot":
            print(p.capture(a.filename, a.primary))
        elif a.action == "key":
            if not 10 <= a.ms <= 10000:
                ap.error("--ms must be 10 to 10000")
            p.key(KEYS[a.button], True)
            try:
                time.sleep(a.ms / 1000)
            finally:
                p.key(KEYS[a.button], False)
        elif a.action in ("tap", "swipe"):
            p.gesture(a.coords, a.ms)
        else:
            print(
                p.call(dict(status="query-status", pause="stop", resume="cont", quit="quit")[a.action])
            )
    finally:
        p.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, EOFError, OSError) as exc:
        sys.exit(str(exc))
