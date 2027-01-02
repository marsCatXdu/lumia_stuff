#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Collect local, time-stamped screen changes for a boot or UI regression test."""

import argparse
import hashlib
import json
import sys
import time
from contextlib import closing
from datetime import datetime, timezone

from panel import MODELS, Panel, folder


def record(run, interval, count):
    # The guest controls its own clock. Use a monotonic host time for these records.
    start = time.monotonic()
    dest = run / datetime.now(timezone.utc).strftime("screens-%Y%m%d-%H%M%S-%f")
    dest.mkdir(mode=0o700)
    print(dest, flush=True)
    previous = None
    with (dest / "index.jsonl").open("x") as log:
        for i in range(count):
            try:
                with closing(Panel(run)) as panel:
                    capture = panel.capture(f".{dest.name}.png")
                    status = panel.call("query-status")["status"]
            except RuntimeError as error:
                if "Close the other panel" in str(error):
                    time.sleep(interval)
                    continue
                if "VM is stopped" in str(error) and previous:
                    return
                raise
            boots = (run / "serial.log").read_bytes().count(b"BdsDxe: starting Boot")
            digest = hashlib.sha256(capture.read_bytes()).hexdigest()
            state = (digest, status, boots)
            if previous != state:
                path = dest / f"{i:05d}.png"
                capture.replace(path)
                entry = dict(
                    file=path.name,
                    elapsed_s=round(time.monotonic() - start, 2),
                    emulator=status,
                    firmware_boot_entries=boots,
                    sha256=digest,
                )
                print(json.dumps(entry), file=log, flush=True)
                print(path.name, entry["elapsed_s"], status, boots, flush=True)
                previous = state
            else:
                capture.unlink()
            if i + 1 < count:
                time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("name")
    parser.add_argument("--interval", type=float, default=10)
    parser.add_argument("--samples", type=int, default=180)
    args = parser.parse_args()
    if not 0.25 <= args.interval <= 3600 or not 1 <= args.samples <= 10000:
        parser.error("Use 0.25–3600 seconds and 1–10000 samples.")
    record(folder(args.model, args.name), args.interval, args.samples)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, EOFError) as error:
        sys.exit(str(error))
