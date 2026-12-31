"""Assemble the pinned test inputs from local files or public sources."""

import argparse
import hashlib
import json
import subprocess
from pathlib import Path


def read_part(item, offset, size, source):
    if source is not None:
        with (source / item["file"]).open("rb") as stream:
            stream.seek(offset)
            return stream.read(size)
    args = [
        "curl",
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--retry",
        "2",
        "--connect-timeout",
        "15",
        "--max-time",
        "90",
        "--max-filesize",
        str(size),
    ]
    if item["file"].lower().endswith(".ffu"):
        args += ["--range", f"{offset}-{offset + size - 1}"]
    return subprocess.run(
        args + [item["url"]], capture_output=False, stdout=subprocess.PIPE, check=True
    ).stdout


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New folder for the extracted files")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--fetch",
        action="store_true",
        help="Read the specified ranges via curl over HTTPS",
    )
    group.add_argument(
        "--source", type=Path, help="Use the local FFUs and DLLs listed in inputs.json"
    )
    args = parser.parse_args()
    items = json.loads(Path(__file__).with_name("inputs.json").read_text())
    blobs = {}
    for name, item in items.items():
        if Path(name).is_absolute() or ".." in Path(name).parts:
            raise ValueError(name)
        print("Reading", name, flush=True)
        data = b"".join(
            read_part(item, offset, size, args.source)
            for offset, size in item["ranges"]
        )
        if hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise SystemExit(f"Unexpected file hash for {name}")
        blobs[name] = data
    args.output.mkdir(parents=True, exist_ok=False)
    for name, data in blobs.items():
        path = args.output / name
        path.parent.mkdir(exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
    print(f"All {len(blobs)} files matched the recorded hashes.")


if __name__ == "__main__":
    main()
