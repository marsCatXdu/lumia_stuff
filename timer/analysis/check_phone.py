"""Read-only checks on local copies of the Lumia 925 SOFTWARE hive, DLLs or App1 entry log.

Python 3.9+ standard library only. No phone connection or registry mount is used.
"""

import argparse
import hashlib
import json
import math
import statistics
import struct
from datetime import datetime
from pathlib import Path

POLICY = r"Microsoft\Windows NT\CurrentVersion\BackgroundModel\Policy"
SNAPSHOT = "Phone snapshot (30-second unit)"


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


def u32(data, offset):
    return struct.unpack_from("<I", data, offset)[0]


def u16(data, offset):
    return struct.unpack_from("<H", data, offset)[0]


class Hive:
    """Small REGF reader limited to the stable path for the requested policy."""

    def __init__(self, source):
        self.stream = source
        header = source.read(4096)
        ensure(len(header) == 4096 and header[:4] == b"regf", "Expected an offline SOFTWARE hive")
        ensure(
            u32(header, 4) == u32(header, 8),
            "Hive has pending recovery. Verify the value in the phone registry editor instead.",
        )
        ensure(u32(header, 0x1C) == 0 and u32(header, 0x2C) == 1, "Unsupported hive type")
        self.limit = 4096 + u32(header, 0x28)
        ensure(source.seek(0, 2) >= self.limit, "Truncated hive")
        self.root = u32(header, 0x24)
        self.budget = 150000

    def cell(self, offset, tag=None):
        self.budget -= 1
        ensure(self.budget >= 0, "Excessively large hive index")
        start = 4096 + offset
        ensure(start + 4 <= self.limit, "Invalid hive cell offset")
        self.stream.seek(start)
        size = -struct.unpack("<i", self.stream.read(4))[0]
        ensure(
            8 <= size <= 8 * 1024 * 1024 and start + size <= self.limit,
            "Bad or unallocated hive cell",
        )
        data = self.stream.read(size - 4)
        ensure(
            len(data) == size - 4 and (tag is None or data[:2] == tag), "Unexpected hive structure"
        )
        return data

    def child_offsets(self, offset, depth=0):
        ensure(depth <= 8, "Invalid index nesting")
        data = self.cell(offset)
        sig = data[:2]
        ensure(sig in (b"ri", b"li", b"lf", b"lh"), "Unsupported key index")
        stride = 8 if sig in (b"lf", b"lh") else 4
        length = u16(data, 2)
        ensure(4 + length * stride <= len(data), "Short key index")
        for i in range(length):
            loc = u32(data, 4 + stride * i)
            if sig == b"ri":
                yield from self.child_offsets(loc, depth + 1)
            else:
                yield loc

    @staticmethod
    def name(data):
        if data[:2] == b"nk":
            start, size, compact = 0x4C, u16(data, 0x48), u16(data, 2) & 0x20
        else:
            start, size, compact = 0x14, u16(data, 2), u16(data, 0x10) & 1
        ensure(start + size <= len(data), "Invalid name length")
        return data[start : start + size].decode("latin-1" if compact else "utf-16le")

    def lookup(self):
        key = self.cell(self.root, b"nk")
        for part in POLICY.split(chr(92)):
            ensure(
                u32(key, 0x14) > 0,
                "Policy path unavailable. Check that this is the phone SOFTWARE hive.",
            )
            for loc in self.child_offsets(u32(key, 0x1C)):
                child = self.cell(loc, b"nk")
                if self.name(child).casefold() == part.casefold():
                    key = child
                    break
            else:
                raise ValueError(
                    "Policy path unavailable. Confirm on the phone before drawing conclusions."
                )
        count = u32(key, 0x24)
        if not count:
            return None
        values = self.cell(u32(key, 0x28))
        ensure(count * 4 <= len(values), "Short value list")
        for index in range(count):
            vk = self.cell(u32(values, index * 4), b"vk")
            if self.name(vk).casefold() != "policyperiod":
                continue
            size = u32(vk, 4)
            ensure(
                u32(vk, 12) == 4 and (size & 0x7FFFFFFF) == 4,
                "PolicyPeriod is present with unexpected type or length. Check it manually.",
            )
            if size & 0x80000000:
                return u32(vk, 8)
            return u32(self.cell(u32(vk, 8)), 0)
        return None


def inspect_policy(file):
    with file.open("rb") as stream:
        value = Hive(stream).lookup()
    print("Phone SOFTWARE hive, " + POLICY)
    if value is None:
        print("PolicyPeriod absent from this copy. The analyzed PSMSRV initializes to 900000 ms.")
    elif value == 0:
        print("PolicyPeriod = 0. This suppresses the periodic rearm in the analyzed path.")
    else:
        print(f"PolicyPeriod = {value} decimal (0x{value:08X}), REG_DWORD")
        selected = min(1800000, max(60000, value))
        print(
            f"Analyzed PSMSRV would select {selected} ms ({selected / 1000:g} seconds) on this input."
        )
    print("This is a file observation. Confirm that it represents the running phone.")


def inspect_dlls(directory):
    db = json.loads(Path(__file__).with_name("hashes.json").read_text(encoding="utf-8"))
    names = db[SNAPSHOT]
    wanted = {k.casefold() for k in names}
    paths = {}
    for f in directory.iterdir():
        k = f.name.casefold()
        if k in wanted and f.is_file():
            ensure(k not in paths, "Duplicate DLL names")
            paths[k] = f
    matching = True
    for name, digest in names.items():
        path = paths.get(name.casefold())
        if not path:
            print(name, "missing")
            matching = False
            continue
        h = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        match = [label for label, item in db.items() if item.get(name) == h.hexdigest()]
        print(name, h.hexdigest())
        print("  " + (", ".join(match) if match else "Unknown to archive"))
        matching = matching and digest == h.hexdigest()
    print(
        "All three files match the analyzed snapshot."
        if matching
        else "Snapshot match incomplete. Do not assume the same timer behavior."
    )


def timestamp(text):
    s = text.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    # WP DateTimeOffset.ToString("o") includes seven fractional digits.
    if len(s) > 26 and s[19] == "." and s[26].isdigit():
        s = s[:26] + s[27:]
    dt = datetime.fromisoformat(s)
    ensure(
        dt.utcoffset() is not None,
        "Use timestamps with UTC offset, such as 2026-11-22T17:34:29+08:00",
    )
    return dt


def measure(path, start, end):
    ensure(end > start, "End time must follow start time")
    raw = path.read_bytes()
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    entries = []
    for line in text.replace("\ufeff", "").splitlines():
        if line.startswith("entry "):
            parts = line.split()
            ensure(len(parts) >= 2, "Malformed entry line")
            t = timestamp(parts[1])
            if start <= t <= end:
                entries.append(t)
    ensure(
        all(a <= b for a, b in zip(entries, entries[1:])),
        "Entry timestamps are out of order. Check the device clock and log.",
    )
    gaps = [(b - a).total_seconds() for a, b in zip(entries, entries[1:])]
    edges = [start] + entries + [end]
    silences = [(b - a).total_seconds() for a, b in zip(edges, edges[1:])]
    duration = (end - start).total_seconds()
    print(
        f"Interval {duration / 60:.1f} min, {len(entries)} recorded entries ({len(entries) * 3600 / duration:.2f} per hour)"
    )
    if gaps:
        print(
            f"Entry gaps in seconds: min {min(gaps):.3f}, median {statistics.median(gaps):.3f}, p95 {sorted(gaps)[math.ceil(0.95 * len(gaps)) - 1]:.3f}, max {max(gaps):.3f}"
        )
        print(
            f"Gaps below 45 s: {sum(g < 45 for g in gaps)}. Above 75 s: {sum(g > 75 for g in gaps)}. Above 90 s: {sum(g > 90 for g in gaps)}."
        )
    idx = silences.index(max(silences))
    print(
        f"Longest silence including boundaries: {silences[idx]:.3f} s, {edges[idx].isoformat()} to {edges[idx + 1].isoformat()}"
    )
    print(
        "Recorded entries only. This tool cannot verify power state, missed log writes or network success."
    )
    return entries, gaps, max(silences)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--software", type=Path, help="Local copy of the phone SOFTWARE hive")
    ap.add_argument(
        "--dll-dir", type=Path, help="Directory containing copies of the three phone DLLs"
    )
    ap.add_argument("--log", type=Path, help="App1 background-log.txt in UTF-8 or UTF-16 with BOM")
    ap.add_argument("--start", help="Start of test with UTC offset")
    ap.add_argument("--end", help="End of test with UTC offset")
    args = ap.parse_args()
    if not (args.software or args.dll_dir or args.log):
        ap.error("Select --software, --dll-dir or --log")
    if bool(args.log) != bool(args.start) or bool(args.log) != bool(args.end):
        ap.error("Pass --log, --start and --end together")
    try:
        if args.dll_dir:
            inspect_dlls(args.dll_dir)
        if args.software:
            inspect_policy(args.software)
        if args.log:
            measure(args.log, timestamp(args.start), timestamp(args.end))
    except (ValueError, OSError, struct.error, IndexError) as e:
        ap.error(str(e))


if __name__ == "__main__":
    main()
