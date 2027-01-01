"""Summarize one Minute Probe TSV. Optionally join the server CSV by the per-request ID."""
import argparse
from collections import Counter
import csv
import math
from pathlib import Path
import statistics

TICKS = 10_000_000


def intervals(title, stamps, first, last):
    print(f"{title}: {len(stamps)}")
    if not stamps:
        print(f"  No samples in {max(0, (last-first)/TICKS):.1f} s.")
        return
    print(f"  From BEGIN to first {(stamps[0]-first)/TICKS:.1f} s, "
          f"last to end {(last-stamps[-1])/TICKS:.1f} s")
    gaps = [(b-a)/TICKS for a, b in zip(stamps, stamps[1:])]
    if not gaps:
        return
    if any(n <= 0 for n in gaps):
        print("  Non-increasing clock. Check the raw log.")
        return
    ordered = sorted(gaps)
    quant = lambda q: ordered[math.ceil(q*len(ordered))-1]
    print(f"  Gaps in seconds, p50 {quant(.5):.2f}, p95 {quant(.95):.2f}, max {ordered[-1]:.2f}")
    print(f"  <30 s: {sum(x<30 for x in gaps)}, 50–70 s: {sum(50<=x<=70 for x in gaps)}, "
          f">90 s: {sum(x>90 for x in gaps)}, >180 s: {sum(x>180 for x in gaps)}")
    if any(x > 90 for x in gaps):
        print("  Longest gaps (start relative to BEGIN, duration):")
        for i in sorted(range(len(gaps)), key=lambda i: gaps[i], reverse=True)[:5]:
            if gaps[i] > 90:
                print(f"    +{(stamps[i]-first)/TICKS:.1f} s   {gaps[i]:.1f} s")


def analyze(path, arrivals=None):
    rows = []
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        stamp, kind, detail, tick = line.split("\t")
        rows.append((int(stamp), kind, detail, int(tick)))
        if kind == "STOP":
            break
    if not rows or rows[0][1] != "BEGIN":
        raise ValueError("Expected the full timing file with a BEGIN record.")
    begin, _, mode, _ = rows[0]
    end = rows[-1][0]
    print(f"{mode}   {(end-begin)/TICKS:.1f} s   {path}")
    if rows[-1][1] != "STOP":
        print("No STOP. The last silent interval and final completion may be missing.")
    else:
        print("Final scheduler exit status:", rows[-1][2])
    discontinuities = sum(abs((q[0]-p[0])/TICKS - ((q[3]-p[3]) % (1<<32))/1000) > 3
                          for p, q in zip(rows, rows[1:]))
    if discontinuities:
        print(f"Clock disagreement over 3 s in {discontinuities} row pairs. Check sleep, reboot or clock changes.")
    events = Counter(r[1] for r in rows)
    print("Events:", ", ".join(f"{k}={v}" for k, v in sorted(events.items())))
    starts = {d:t for t,k,d,_ in rows if k == "START"}
    ok = {d:t for t,k,d,_ in rows if k == ("OK" if mode.endswith("HTTP") else "LOCAL")}
    intervals("Agent starts", list(starts.values()), begin, end)
    intervals("Completed round trips" if mode.endswith("HTTP") else "Local completions",
              list(ok.values()), begin, end)
    if starts:
        print(f"Completions per start: {len(starts.keys() & ok.keys())}/{len(starts)}")
    if mode.endswith("HTTP") and ok:
        times = [(t-starts[r])/TICKS for r,t in ok.items() if r in starts]
        if times:
            print(f"Start to validated reply, median {statistics.median(times):.3f} s, max {max(times):.3f} s")
    if arrivals and mode.endswith("HTTP"):
        with Path(arrivals).open(encoding="utf-8-sig", newline="") as f:
            seen = Counter(r["request"] for r in csv.DictReader(f) if r["request"] in starts)
        print("Starts absent from supplied server CSV:", len(starts.keys()-seen.keys()))
        print("Server got a request without a logged OK:", len(seen.keys()-ok.keys()))
        print("Logged OK absent from supplied server CSV:", len(ok.keys()-seen.keys()))
        print("Extra arrivals for the same ID:", sum(n-1 for n in seen.values()))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("log", type=Path)
    p.add_argument("--arrivals", type=Path)
    a = p.parse_args()
    analyze(a.log, a.arrivals)
