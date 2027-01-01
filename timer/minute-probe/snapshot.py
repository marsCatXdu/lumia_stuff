"""Preserve a supplied scheduler DLL and a small provenance record without changing the source."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import struct


def preserve(source, os_version, tag, out):
    source = Path(source).resolve(strict=True)
    if source.is_dir():
        source = source / "Windows" / "System32" / "BNService.dll"
    data = source.read_bytes()
    if data[:2] != b"MZ" or len(data) < 64:
        raise ValueError("Expected a Windows DLL, found no DOS header.")
    offset = struct.unpack_from("<I", data, 60)[0]
    if offset + 24 > len(data) or data[offset:offset+4] != b"PE\0\0":
        raise ValueError("No PE header. The source has not been modified.")
    machine, sections, build = struct.unpack_from("<HHI", data, offset+4)
    sha = hashlib.sha256(data).hexdigest()
    stamp = datetime.now(timezone.utc)
    folder = Path(out).resolve() / (stamp.strftime("%Y%m%dT%H%M%S%fZ") + "-" + tag + "-" + sha[:10])
    if folder == source.parent or source.parent in folder.parents:
        raise ValueError("Choose an output folder away from the source Windows directory.")
    folder.mkdir(parents=True, exist_ok=False)
    copy = folder / source.name
    copy.write_bytes(data)
    if copy.read_bytes() != data:
        raise IOError("Copy verification failed.")
    record = {"device":"Lumia 925", "os_version_as_reported":os_version, "label":tag,
              "copied_utc":stamp.isoformat(), "name":source.name, "bytes":len(data),
              "sha256":sha, "machine":hex(machine), "sections":sections, "pe_timestamp_field":hex(build)}
    (folder / "record.json").write_text(json.dumps(record, indent=2)+"\n", encoding="utf-8")
    print(folder, sha)
    return folder


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path, help="Path to one DLL, or a mounted MainOS root")
    p.add_argument("--os", default="unknown", help="Exact version as reported on the phone")
    p.add_argument("--tag", choices=["installed","stock","other"], default="installed")
    p.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "snapshots")
    a = p.parse_args()
    preserve(a.source, a.os, a.tag, a.out)
