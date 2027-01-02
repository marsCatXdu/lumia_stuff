#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Optional downloads of public archive inputs for a private, authorized test."""

import argparse
import os
import shutil
import subprocess as sp
import time

from wp import FW, MODELS, STATE, prepare, sha, stage

QCDX = (
    "https://archive.org/download/fluid8660-8.0.9513.258-extracted/Phone-9513-QCDX-touch-20261105.7z"
)
QCDX_HASH = "9e188eafa7c7dce524db6234569f7e4ccc0483e7009a6f05b7794e476ba55429"
PART = 16 * 1024**2


def fetch(url, size, checksum):
    dest = STATE / "downloads" / url.split("/")[-1]
    dest.parent.mkdir(exist_ok=True, parents=True)
    if dest.exists():
        if sha(dest) != checksum:
            raise ValueError(f"Cached file mismatch: {dest}")
        return dest
    tmp = dest.with_suffix(dest.suffix + ".partial")
    if tmp.is_symlink() or (tmp.exists() and not tmp.is_file()):
        raise ValueError("Unexpected download destination")
    with tmp.open("ab") as file:
        start = file.tell()
        if start > size:
            raise ValueError(f"Oversized file: {tmp}")
        while start < size:
            end = min(size, start + PART)
            for attempt in range(4):
                result = sp.run(
                    [
                        "curl",
                        "--proto",
                        "=https",
                        "--proto-redir",
                        "=https",
                        "-fsSL",
                        "--connect-timeout",
                        "20",
                        "--max-time",
                        "240",
                        "--range",
                        f"{start}-{end - 1}",
                        "--max-filesize",
                        str(end - start),
                        url,
                    ],
                    stdout=sp.PIPE,
                )
                if result.returncode == 0 and len(result.stdout) == end - start:
                    break
                time.sleep(2**attempt)
            else:
                raise RuntimeError(f"Range download stopped at {start}. Run again to resume.")
            file.write(result.stdout)
            file.flush()
            start = end
            print(f"{dest.name[:14]} {start / size:.1%}", flush=True)
    if sha(tmp) != checksum:
        raise ValueError(f"Unexpected hash. Inspect or remove {tmp}.")
    tmp.rename(dest)
    return dest


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("model", choices=MODELS)
    a = ap.parse_args()
    if (STATE / a.model / "base").exists():
        raise SystemExit("A prepared base exists already.")
    fw = STATE / "downloads/firmware"
    if not fw.exists():
        exe = shutil.which("7zz") or shutil.which("7z")
        if not exe:
            raise SystemExit("7zz or 7z is needed to extract the two firmware files.")
        archive = fetch(QCDX, 223199877, QCDX_HASH)
        with stage(fw) as tmp:
            sp.run([exe, "e", archive, *["firmware/" + f for f in FW]], cwd=tmp, check=True)
            for f in FW:
                if sha(tmp / f) != FW[f]:
                    raise ValueError(f"Wrong firmware: {f}")
    spec = MODELS[a.model]
    ffu = fetch(spec["source"], spec["bytes"], spec["sha256"])
    prepare(a.model, ffu, fw)


if __name__ == "__main__":
    main()
