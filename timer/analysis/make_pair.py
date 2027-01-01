"""Reproduce a single recorded WP8.1 timer experiment in a NEW local folder.

Python 3.9+. No network, privilege, registry, volume or live device access is
needed. Treat all outputs as private. A hash match cannot verify bootability.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
from zipfile import ZipFile, BadZipFile

TRIGGER = "Windows.ApplicationModel.Background.TimeBroker.dll"
BROKER = "TimeBrokerServer.dll"
PSM = "PSMSRV.dll"
LENGTHS = {TRIGGER: 40960, BROKER: 192512, PSM: 122880}
CHANGES = {
    TRIGGER: ((0x1E4E, 0x1F8E), (0x1E94, 0x1FD4), 8),
    BROKER: ((0xC59A, 0xC5BA, 0xC640, 0x13C6E, 0x13C76), (0xC64C, 0x13D48), 11),
}


def require(result, message):
    if not result:
        raise ValueError(message)


def label(name):
    return name if name == BROKER else name.upper()


def verified(data, name, expected):
    require(len(data) == LENGTHS[name], "Unexpected file length for " + name)
    digest = hashlib.sha256(data).hexdigest()
    require(digest == expected[label(name)], "Unrecognized file for " + name)
    return data


def load(source):
    db = json.loads(Path(__file__).with_name("hashes.json").read_text(encoding="utf-8"))
    stock, live = db["Original backup"], db["Phone snapshot (30-second unit)"]
    originals = {}
    allowed = {n.lower(): n for n in LENGTHS}
    with ZipFile(source) as z:
        require(len(z.infolist()) <= 4, "Use only the three root DLLs and optional report.txt")
        for item in z.infolist():
            key = item.filename.lower()
            if key == "report.txt":
                continue
            require(key in allowed, "Unexpected ZIP member. Use the original three root DLLs")
            name = allowed[key]
            require(name not in originals, "Duplicate input")
            require(item.file_size == LENGTHS[name], "Unexpected input size for " + name)
            originals[name] = verified(z.read(item), name, live if name == PSM else stock)
    require(originals.keys() == LENGTHS.keys(), "All three original files are required")
    patched = {}
    for name, (counts, units, difference) in CHANGES.items():
        data = bytearray(originals[name])
        for offset in counts:
            require(data[offset] == 15, "Unrecognized count")
            data[offset] = 1
        for offset in units:
            require(struct.unpack_from("<I", data, offset)[0] == 600000000, "Unrecognized unit")
            struct.pack_into("<I", data, offset, 300000000)
        require(sum(a != b for a, b in zip(data, originals[name])) == difference, "Unexpected diff")
        patched[name] = verified(bytes(data), name, live)
    return originals, patched


def prepare(source, output):
    originals, patched = load(source)
    output.mkdir(mode=0o700, exist_ok=False)
    for folder in ("Install", "Restore", "Replay"):
        (output / folder).mkdir(mode=0o700)
    outputs = {Path("Replay") / label(PSM): originals[PSM]}
    for name, data in patched.items():
        outputs[Path("Restore") / name] = originals[name]
        outputs[Path("Install") / name] = data
        outputs[Path("Replay") / label(name)] = data
    for path, data in outputs.items():
        with (output / path).open("xb") as f:
            f.write(data)
        require((output / path).read_bytes() == data, "Write verification failed")
    print("All three inputs and both output pairs verified. Keep every output private.")
    print("Install and Restore each contain two files. Replay is for offline analysis only.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("archive", type=Path)
    ap.add_argument("new_folder", type=Path)
    args = ap.parse_args()
    try:
        prepare(args.archive, args.new_folder)
    except (OSError, KeyError, ValueError, BadZipFile, RuntimeError) as exc:
        ap.exit(1, "STOP. " + str(exc) + ". Discard any partial output.\n")
