"""Synthetic background task logs."""

import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from measure import measure, timestamp


class LogTests(unittest.TestCase):
    def test_relative_thresholds(self):
        start = timestamp("2026-01-01T10:00:00Z")
        end = timestamp("2026-01-01T10:10:00Z")
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "test.log"
            p.write_text(
                "entry 2026-01-01T10:01:00Z\nentry 2026-01-01T10:03:00Z\n", encoding="utf-8"
            )
            for target, expected in [(60, "Above 90 s: 1"), (120, "Above 150 s: 0")]:
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    _, gaps, silence = measure(p, start, end, target)
                self.assertEqual((gaps, silence), ([120], 420))
                self.assertIn(expected, out.getvalue())
            for target in [0, -1, float("inf"), float("nan")]:
                with self.assertRaises(ValueError):
                    measure(p, start, end, target)

    def test_log_boundaries(self):
        start = timestamp("2026-01-01T18:00:00Z")
        end = timestamp("2026-01-01T19:00:00Z")
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            path = Path(d) / "test.log"
            for enc in ("utf-8", "utf-8-sig", "utf-16"):

                def trial(times, encoding=enc):
                    path.write_text(
                        "".join(f"entry {t}\ntoast ok {t}\n" for t in times), encoding=encoding
                    )
                    return measure(path, start, end)

                entries, gaps, silence = trial(
                    [f"2026-01-01T18:{x:02d}:01.0000000Z" for x in range(60)]
                )
                self.assertEqual((len(entries), len(gaps), silence), (60, 59, 60))
                self.assertEqual(trial([])[2], 3600)
                self.assertEqual(trial(["2026-01-01T18:01:00Z"])[2], 3540)
                self.assertEqual(trial(["2026-01-01T18:01:00Z", "2026-01-01T18:01:00Z"])[1], [0])
                with self.assertRaises(ValueError):
                    trial(["2026-01-01T18:02:00Z", "2026-01-01T18:01:00Z"])
                with self.assertRaises(ValueError):
                    trial(["2026-01-01T18:02:00"])

    def test_offsets_and_boundaries(self):
        start = timestamp("2026-01-01T10:00:00Z")
        end = timestamp("2026-01-01T10:05:00Z")
        with tempfile.TemporaryDirectory() as d, contextlib.redirect_stdout(io.StringIO()):
            path = Path(d) / "test.log"
            path.write_text(
                "entry 2026-01-01T09:59:59Z\n"
                "entry 2026-01-01T10:00:00Z\n"
                "entry 2026-01-01T11:01:00+01:00\n"
                "entry 2026-01-01T10:05:00Z\n"
                "entry 2026-01-01T10:05:01Z\n",
                encoding="utf-8",
            )
            entries, gaps, silence = measure(path, start, end)
            self.assertEqual((len(entries), gaps, silence), (3, [60, 240], 240))
            with self.assertRaises(ValueError):
                measure(path, end, start)


if __name__ == "__main__":
    unittest.main()
