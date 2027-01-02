#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only comparison of the immediate MainOS System32 DLL directory in stock FFUs."""

import argparse
import csv
import hashlib
import itertools
import json
import sys

from dissect.ntfs import NTFS
from dissect.util.stream import RangeStream
from wp import MODELS, STATE


def index(model):
    base = STATE / model / "base"
    report = json.loads((base / "audit.json").read_text())
    if MODELS[model]["sha256"] != report["ffu_sha256"]:
        raise ValueError("Wrong base for " + model)
    result = {}
    with (base / "disk.raw").open("rb") as file:
        fs = NTFS(RangeStream(file, *report["main"]))
        directory = fs.mft.get("Windows/System32").listdir(ignore_dos=True)
        for name, entry in directory.items():
            key = name.casefold()
            if not key.endswith(".dll"):
                continue
            if key in result:
                raise ValueError("Duplicate name: " + key)
            record = entry.dereference()
            if not record.is_file():
                continue
            digest = hashlib.sha256()
            stream = record.open()
            total = 0
            while buf := stream.read(256 * 1024):
                digest.update(buf)
                total += len(buf)
            if total != record.size():
                raise ValueError("Short data: " + key)
            result[key] = digest.hexdigest()
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("models", nargs="+", choices=MODELS)
    args = p.parse_args()
    data = {k: index(k) for k in args.models}
    csvout = csv.writer(sys.stdout, lineterminator="\n")
    csvout.writerow(["system32_dll", *data])
    for file in sorted(set.union(*(set(t) for t in data.values()))):
        csvout.writerow([file] + [table.get(file, "") for table in data.values()])
    for k, v in data.items():
        print(k, len(v), "DLLs", file=sys.stderr)
    for group in range(2, len(data) + 1):
        for keys in itertools.combinations(data, group):
            common = set.intersection(*(set(data[k]) for k in keys))
            matches = sum(len({data[k][n] for k in keys}) == 1 for n in common)
            print(
                "/".join(keys),
                len(common),
                "shared names,",
                matches,
                "byte-identical,",
                len(common) - matches,
                "different",
                file=sys.stderr,
            )


if __name__ == "__main__":
    main()
