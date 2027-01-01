import contextlib
from io import StringIO
import sys
import tempfile
import unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import analyze
import snapshot


class KitTest(unittest.TestCase):
    def test_run(self):
        with tempfile.TemporaryDirectory() as tmp:
            log, csv = Path(tmp) / "run.tsv", Path(tmp) / "arrivals.csv"
            events = [(0,"BEGIN","OS_HTTP"),(60,"START","a"),(61,"OK","a"),
                      (120,"START","b"),(128,"TIMEOUT","b"),(300,"START","c"),
                      (301,"OK","c"),(305,"STOP","Completed")]
            log.write_text("".join(f"{630000000000000000+t*10**7}\t{kind}\t{detail}\t{t*1000}\n"
                                   for t,kind,detail in events))
            csv.write_text("received_utc,run,request,gap_s\n0,r,a,\n0,r,c,240\n")
            output = StringIO()
            with contextlib.redirect_stdout(output):
                analyze.analyze(log, csv)
            self.assertIn("Completions per start: 2/3", output.getvalue())
            self.assertIn("max 180.00", output.getvalue())
            self.assertIn("max 240.00", output.getvalue())
            self.assertIn("last to end 4.0 s", output.getvalue())
            self.assertIn("Starts absent from supplied server CSV: 1", output.getvalue())

    def test_silence(self):
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "run.tsv"
            log.write_text("630000000000000000\tBEGIN\tDEV_LOCAL\t0\n630000036000000000\tSTOP\tabsent\t3600000\n")
            output = StringIO()
            with contextlib.redirect_stdout(output):
                analyze.analyze(log)
            self.assertIn("No samples in 3600.0 s", output.getvalue())

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            dll = ROOT / ".work/MinuteAgent.dll"
            before = dll.read_bytes()
            with contextlib.redirect_stdout(StringIO()):
                saved = snapshot.preserve(dll, "synthetic", "other", tmp)
            self.assertEqual(before, (saved / dll.name).read_bytes())
            self.assertEqual(before, dll.read_bytes())
            with self.assertRaises(ValueError):
                snapshot.preserve(ROOT / "analyze.py", "synthetic", "other", tmp)


if __name__ == "__main__":
    unittest.main()
