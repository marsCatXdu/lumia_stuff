"""Read-only identity check for an installed Windows Phone DLL and an optional stock copy."""
from pathlib import Path
import argparse
import hashlib
import json
import sys

import pefile


def describe(path):
    data = Path(path).read_bytes()
    image = pefile.PE(data=data, fast_load=True)
    image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_RESOURCE"]])
    v = getattr(image, "VS_FIXEDFILEINFO", [])
    version = None
    if v:
        hi, lo = v[0].FileVersionMS, v[0].FileVersionLS
        version = ".".join(map(str, [hi >> 16, hi & 65535, lo >> 16, lo & 65535]))
    sections = []
    for section in image.sections:
        start, size = section.PointerToRawData, section.SizeOfRawData
        if size and start + size > len(data):
            raise ValueError("Truncated PE section")
        sections.append({
            "name": section.Name.rstrip(b"\0").decode("ascii", "replace"),
            "rva": section.VirtualAddress, "raw_start": start, "raw_size": size,
            "virtual_size": section.Misc_VirtualSize,
            "sha256": hashlib.sha256(data[start:start+size]).hexdigest(),
        })
    return {"name": Path(path).name, "sha256": hashlib.sha256(data).hexdigest(),
            "file_version": version, "machine": hex(image.FILE_HEADER.Machine),
            "timestamp_field": image.FILE_HEADER.TimeDateStamp,
            "file_size": len(data), "sections": sections}, data


def compare(current, reference):
    a, raw_a = current
    b, raw_b = reference
    if raw_a == raw_b:
        return {"identical": True}
    def identity(x):
        return (x["machine"], x["file_version"], x["timestamp_field"],
                [(s["name"], s["rva"], s["raw_start"], s["raw_size"], s["virtual_size"])
                 for s in x["sections"]])
    if identity(a) != identity(b) or a["file_version"] is None:
        return {"identical":False, "status":"Version, timestamp or layout unavailable or different. "
                "No aligned comparison. Confirm the exact firmware build."}
    counts = []
    total = 0
    for section in a["sections"]:
        i = section["raw_start"]
        j = i + section["raw_size"]
        count = sum(x != y for x,y in zip(raw_a[i:j], raw_b[i:j]))
        if count:
            counts.append({"section":section["name"], "different_bytes":count})
            total += count
    return {"identical":False, "changed_sections":counts, "changed_section_bytes":total,
            "note":"Matching metadata is a sanity check only. Counts exclude headers and trailing data."}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("installed", type=Path)
    p.add_argument("--stock", type=Path)
    args = p.parse_args()
    try:
        now = describe(args.installed)
        result = {"installed": now[0]}
        if args.stock:
            original = describe(args.stock)
            result["stock"] = original[0]
            result["comparison"] = compare(now, original)
        print(json.dumps(result, indent=2))
    except (pefile.PEFormatError, OSError, ValueError) as error:
        sys.exit(str(error))
