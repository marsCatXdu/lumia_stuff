#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Hardware-free Linux x86-64 build and regression tests for WP8.1."""

import argparse
import fcntl
import os
import platform
import subprocess as sp
import sys
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"
SRC = ROOT / "src"
OPTIONS = """--target-list=arm-softmmu --enable-fdt=internal --enable-pixman --enable-png
--disable-slirp --disable-cocoa --enable-tools --disable-docs --disable-debug-info
--disable-werror --disable-rust --disable-sdl --disable-gtk --enable-vnc
--disable-guest-agent --disable-download --disable-linux-user --disable-bsd-user
--without-default-features --enable-tcg""".split()


def build(work, jobs):
    if platform.system() != "Linux" or platform.machine() != "x86_64":
        raise SystemExit("This build targets Linux x86-64.")
    if any(c.isspace() or c in ":," for c in str(work)):
        raise SystemExit("Choose a build path without whitespace, commas or colons.")
    spec = spec_from_file_location("upstream", SRC / "emulator/qemu/build.py")
    upstream = module_from_spec(spec)
    spec.loader.exec_module(upstream)
    work.mkdir(parents=True, exist_ok=True)
    with (work / ".build.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        source = upstream.prepare_source(work, ROOT / "vendor")
        # The extra Linux patch lives separately from the upstream series.
        patch = ROOT / "panel-hid.patch"
        if (
            sp.run(
                ["git", "apply", "--check", patch], cwd=source, check=False, capture_output=True
            ).returncode
            == 0
        ):
            sp.run(["git", "apply", patch], cwd=source, check=True)
        else:
            sp.run(["git", "apply", "--check", "--reverse", patch], cwd=source, check=True)
        obj = work / "obj"
        obj.mkdir(exist_ok=True)
        sp.run([source / "configure", f"--python={sys.executable}", *OPTIONS], check=True, cwd=obj)
        sp.run(
            ["ninja", "-j", str(jobs), "qemu-system-arm", "qemu-img", "qemu-io"],
            cwd=obj,
            check=True,
        )
        upstream.install(source / "pc-bios/vgabios-stdvga.bin", BIN / "pc-bios/vgabios-stdvga.bin")
        for binary in ("qemu-system-arm", "qemu-img", "qemu-io"):
            upstream.install(obj / binary, BIN / binary)


def test():
    env = os.environ | {"WP8_TEST_QEMU": str(BIN / "qemu-system-arm")}
    for prog in ("qemu-system-arm", "qemu-img", "qemu-io"):
        sp.run([BIN / prog, "--version"], check=True)
    for name in ("mdp4", "adreno225", "touch", "tcg"):
        sp.run([sys.executable, SRC / "tests" / f"{name}.py"], env=env, check=True)
    sp.run([sys.executable, ROOT / "check_hid.py"], env=env, check=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--work", type=Path, default=ROOT / "build")
    ap.add_argument("-j", type=int, default=min(6, os.cpu_count() or 2))
    ap.add_argument("--test-only", action="store_true")
    args = ap.parse_args()
    if not args.test_only:
        build(args.work.resolve(), args.j)
    test()
