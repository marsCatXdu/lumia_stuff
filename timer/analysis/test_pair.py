"""Local regression checks. Run with a known-good private ZIP. No writes to the inputs."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import sys
from make_pair import prepare, TRIGGER, BROKER, PSM, load


def test(source):
    raw, changed = load(source)
    with TemporaryDirectory() as d:
        p = Path(d)
        out = p / "case"
        prepare(source, out)
        for key in (TRIGGER, BROKER):
            if (out / "Restore" / key).read_bytes() != raw[key]:
                raise RuntimeError("Backup differs")
        try:
            prepare(source, out)
        except FileExistsError:
            pass
        else:
            raise RuntimeError("Overwrite was allowed")
        for case in ("unknown", "missing", "truncated", "mixed", "extra", "duplicate", "psm"):
            bad = raw.copy()
            if case == "unknown":
                bad[TRIGGER] = bytes(len(raw[TRIGGER]))
            elif case == "missing":
                del bad[BROKER]
            elif case == "truncated":
                bad[BROKER] = bad[BROKER][:-1]
            elif case == "mixed":
                bad[TRIGGER] = changed[TRIGGER]
            elif case == "extra":
                bad["../test.txt"] = b""
            elif case == "duplicate":
                bad[TRIGGER.lower()] = raw[TRIGGER]
            else:
                bad[PSM] = bytes(len(raw[PSM]))
            with ZipFile(p / "bad.zip", "w") as z:
                for key, value in bad.items():
                    z.writestr(key, value)
            try:
                prepare(p / "bad.zip", p / "bad")
            except ValueError:
                if (p / "bad").exists():
                    raise RuntimeError("Unexpected output on validation failure")
            else:
                raise RuntimeError("Accepted " + case)
    print("Round trip, existing folder and seven invalid-input cases passed.")


if __name__ == "__main__":
    test(Path(sys.argv[1]))
