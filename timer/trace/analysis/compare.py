"""Read-only identification using local copies. No code from a DLL is executed."""

import argparse
import hashlib
import json
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("directory", type=Path)
    args = ap.parse_args()
    if not args.directory.is_dir():
        ap.error("Supply a local folder of copied files")
    db = json.loads(Path(__file__).with_name("reference.json").read_text(encoding="utf-8"))
    files = list(args.directory.iterdir())
    for name, variants in db.items():
        matches = [p for p in files if p.name.casefold() == name.casefold() and p.is_file()]
        if len(matches) != 1:
            print(name, "missing" if not matches else "ambiguous")
            continue
        digest = hashlib.sha256()
        try:
            with matches[0].open("rb") as fp:
                for chunk in iter(lambda: fp.read(131072), b""):
                    digest.update(chunk)
        except OSError as e:
            print(name, e)
            continue
        labels = [k for k, v in variants.items() if v == digest.hexdigest()]
        print(name, ", ".join(labels) or "unknown", digest.hexdigest())


if __name__ == "__main__":
    main()
