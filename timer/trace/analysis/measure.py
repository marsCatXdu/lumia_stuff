"""Check background task entry cadence over a supplied test window."""

import argparse
import math
import statistics
from datetime import datetime
from pathlib import Path


def ensure(condition, reason):
    if not condition:
        raise ValueError(reason)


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
        "Use timestamps with UTC offset, such as 2026-01-01T12:00:00+00:00",
    )
    return dt


def measure(path, start, end, target_seconds=60):
    ensure(end > start, "End time must follow start time")
    ensure(
        math.isfinite(target_seconds) and target_seconds > 0, "Target must be positive and finite"
    )
    short, long, severe = (target_seconds * k for k in (0.75, 1.25, 1.5))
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
        f"Target {target_seconds:g} s. Nominal periods in window {duration / target_seconds:.2f}."
    )
    print(
        f"Interval {duration / 60:.1f} min, {len(entries)} recorded entries ({len(entries) * 3600 / duration:.2f} per hour)"
    )
    if gaps:
        print(
            f"Entry gaps in seconds: min {min(gaps):.3f}, median {statistics.median(gaps):.3f}, p95 {sorted(gaps)[math.ceil(0.95 * len(gaps)) - 1]:.3f}, max {max(gaps):.3f}"
        )
        print(
            f"Gaps below {short:g} s: {sum(g < short for g in gaps)}. "
            f"Above {long:g} s: {sum(g > long for g in gaps)}. "
            f"Above {severe:g} s: {sum(g > severe for g in gaps)}."
        )
    else:
        print("Fewer than two entries. No interval estimate.")
    idx = silences.index(max(silences))
    print(
        f"Longest silence including boundaries: {silences[idx]:.3f} s, {edges[idx].isoformat()} to {edges[idx + 1].isoformat()}"
    )
    print(
        "Recorded entries only. This tool cannot verify power state, missed log writes or network success."
    )
    return entries, gaps, max(silences)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", required=True, type=Path, help="UTF-8 or UTF-16 with BOM")
    parser.add_argument("--start", required=True, help="Start of test with UTC offset")
    parser.add_argument("--end", required=True, help="End of test with UTC offset")
    parser.add_argument(
        "--target-seconds", type=float, default=60, help="Nominal test interval, default 60"
    )
    args = parser.parse_args()
    try:
        measure(args.log, timestamp(args.start), timestamp(args.end), args.target_seconds)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
