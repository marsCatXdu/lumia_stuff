"""Summarize factory NVI instructions. Never execute them or emit opaque values."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOICE = "/nv/item_files/modem/mmode/voice_domain_pref"
NAMES = re.compile(r"ims(?!i)|volte|qipcall", re.IGNORECASE)


def summarize(data):
    writes = deletes = items = names = 0
    voice = "absent"
    for line in data.splitlines():
        if not line.strip():
            continue
        record = json.loads(line)
        method = record["method"]
        params = record["params"]
        if method == "WriteNVData":
            items += 1
            continue
        path = params["FilePath"].lower()
        if method == "DeleteEFSData":
            # A delete may also have a Data field.
            deletes += 1
            if path == VOICE:
                voice = "delete"
            continue
        if method != "WriteEFSData":
            raise ValueError("Unexpected instruction")
        writes += 1
        names += int(bool(NAMES.search(path)))
        if path == VOICE:
            value = params["Data"]
            if len(value) != 1 or type(value[0]) is not int or not 0 <= value[0] <= 255:
                raise ValueError("Expected one voice preference byte")
            voice = str(value[0])
    return {
        "voice_domain_pref": voice,
        "matched_ims_writes": names,
        "efs_writes": writes,
        "efs_deletes": deletes,
        "numeric_writes": items,
    }


def records(name):
    with (HERE / "results" / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def survey(cache, fetch, source):
    from ffu import MainOS

    pins = [r for r in records("sha256.csv") if r["path"].lower().endswith(".nvi")]
    for image in records("images.csv"):
        code = image["sample"]
        with MainOS(image, cache, source=source, fetch=fetch) as os_image:
            for pin in pins:
                if pin["sample"] != code:
                    continue
                data = os_image.file(pin["path"])
                if hashlib.sha256(data).hexdigest() != pin["sha256"]:
                    raise ValueError(f"Hash mismatch for {code} {pin['path']}")
                yield dict(
                    sample=code, template=Path(pin["path"]).name, **summarize(data)
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out", type=Path, default=HERE / "reproduced" / "provisioning.csv"
    )
    parser.add_argument("--cache", type=Path, default=HERE / "work")
    inputs = parser.add_mutually_exclusive_group()
    inputs.add_argument(
        "--fetch", action="store_true", help="Fetch missing firmware ranges"
    )
    inputs.add_argument("--source", type=Path, help="Directory of local factory FFUs")
    args = parser.parse_args()
    rows = list(survey(args.cache, args.fetch, args.source))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)
    print(f"Verified and summarized {len(rows)} templates")


if __name__ == "__main__":
    main()
