"""Recreate the portable Debian x86-64 environment and run the build. No system installation."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".work" / "debian"
DEBS = LOCAL / "debs"
PREFIX = LOCAL / "toolchain"
MIRROR = "https://deb.debian.org/debian/pool/main/"


def fetch(pair):
    expected, name = pair
    file = DEBS / Path(name).name
    data = file.read_bytes() if file.exists() else None
    if data is None or hashlib.sha256(data).hexdigest() != expected:
        with urllib.request.urlopen(MIRROR + name, timeout=60) as r:
            data = r.read(8 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != expected:
            raise RuntimeError("Unexpected package hash for " + name)
        file.write_bytes(data)
    return file


def main():
    if sys.platform != "linux" or platform.machine() != "x86_64" or not shutil.which("dpkg-deb"):
        sys.exit("Use Debian 13 x86-64 with dpkg-deb, or use build.py with an installed Mono toolchain.")
    DEBS.mkdir(parents=True, exist_ok=True)
    ws = ROOT / "tools/debian-packages.sha256"
    pinned = [line.split() for line in ws.read_text().splitlines() if line.strip()]
    with ThreadPoolExecutor(4) as executor:
        for file in executor.map(fetch, pinned):
            subprocess.run(["dpkg-deb", "-x", str(file), str(PREFIX)], check=True)
    usr = PREFIX / "usr"
    bindir = LOCAL / "bin"
    bindir.mkdir(exist_ok=True)
    for name, args in [("mono", ""), ("mcs", '"$MONO_PATH/mcs.exe" ')]:
        path = bindir / name
        path.write_text('#!/bin/sh\nexec "$WP_MONO" ' + args + '"$@"\n')
        path.chmod(0o755)
    env = os.environ.copy()
    env.update({"WP_MONO": str(usr / "bin/mono-sgen"),
                "MONO_PATH": str(usr / "lib/mono/4.5"),
                "MONO_CFG_DIR": str(PREFIX / "etc"),
                "MONO_GAC_PREFIX": str(usr),
                "PATH": os.pathsep.join([str(bindir), str(usr / "bin"), env.get("PATH", "")]),
                "LD_LIBRARY_PATH": str(usr / "lib/x86_64-linux-gnu")})
    for cmd in (["mcs","--version"], [sys.executable,"build.py",*sys.argv[1:]],
                [sys.executable,"tests/test_host.py"], [sys.executable,"tests/test_tools.py"]):
        subprocess.run(cmd, env=env, cwd=ROOT, check=True)


if __name__ == "__main__":
    main()
