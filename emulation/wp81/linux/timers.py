# SPDX-License-Identifier: GPL-2.0-or-later
"""Compare known WP8.1 DLLs, then optionally reconstruct the old trial in a VM child."""

import hashlib
import json
import struct
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
KNOWN = json.loads((HERE / "timer-hashes.json").read_text())
# Corresponding input hashes and changes from marsCatXdu/lumia_stuff timer/analysis.
EDITS = {
    "WINDOWS.APPLICATIONMODEL.BACKGROUND.TIMEBROKER.DLL": ((0x1E4E, 0x1F8E), (0x1E94, 0x1FD4)),
    "TimeBrokerServer.dll": ((0xC59A, 0xC5BA, 0xC640, 0x13C6E, 0x13C76), (0xC64C, 0x13D48)),
}


def digest(buf):
    return hashlib.sha256(buf).hexdigest()


def variant(original, name):
    if digest(original) != KNOWN["stock"][name]:
        raise ValueError(f"Unrecognized original {name}")
    buf = bytearray(original)
    counts, units = EDITS[name]
    for pos in counts:
        if buf[pos] != 15:
            raise ValueError("Unexpected count")
        buf[pos] = 1
    for pos in units:
        if struct.unpack_from("<I", buf, pos)[0] != 600000000:
            raise ValueError("Unexpected timer unit")
        struct.pack_into("<I", buf, pos, 300000000)
    if digest(buf) != KNOWN["trial"][name]:
        raise ValueError(f"Unrecognized result {name}")
    return buf


def inspect(raw, main, edit=False):
    from dissect.ntfs import NTFS
    from dissect.util.stream import RangeStream

    pos, length = main
    hashes, replacements = {}, {}
    with raw.open("rb") as disk:
        fs = NTFS(RangeStream(disk, pos, length))
        for name in KNOWN["stock"]:
            record = fs.mft.get("Windows/System32/" + name)
            data = record.open().read()
            hashes[name] = digest(data)
            if not edit or name not in EDITS:
                continue
            target = variant(data, name)
            off = 0
            for start, clusters in record.dataruns():
                if start is None or start < 0 or clusters <= 0:
                    raise ValueError("Expected allocated, uncompressed data")
                extent = min(len(data) - off, clusters * fs.cluster_size)
                loc = pos + start * fs.cluster_size
                if extent <= 0 or loc + extent > pos + length or extent % 512:
                    raise ValueError("Bad extent")
                disk.seek(loc)
                if disk.read(extent) != data[off : off + extent]:
                    raise ValueError("Extents do not contain the expected bytes")
                for k in range(0, extent, 512):
                    j = off + k
                    if data[j : j + 512] != target[j : j + 512]:
                        if loc + k in replacements:
                            raise ValueError("Overlapping extent")
                        replacements[loc + k] = bytes(target[j : j + 512])
                off += extent
            if off != len(data):
                raise ValueError("Incomplete file mapping")
    if edit and hashes != KNOWN["stock"]:
        raise ValueError("Need the exact stock trio")
    return hashes, replacements


def apply_trial(folder, main):
    # Operate on a fresh, offline qcow2 child only. Never mount a host volume.
    image, io = HERE / "bin/qemu-img", HERE / "bin/qemu-io"

    def run(*args):
        subprocess.run(args, check=True, cwd=folder)

    with TemporaryDirectory(dir=folder) as tmp:
        raw = Path(tmp) / "check.raw"
        run(image, "convert", "-f", "qcow2", "-O", "raw", "disk.qcow2", raw)
        original, sectors = inspect(raw, main, edit=True)
        differences = 0
        with raw.open("r+b") as stream:
            for pos, sector in sorted(sectors.items()):
                stream.seek(pos)
                differences += sum(x != y for x, y in zip(sector, stream.read(512)))
                stream.seek(pos)
                stream.write(sector)
        if differences != 19 or inspect(raw, main)[0] != KNOWN["trial"]:
            raise ValueError("Unexpected temporary image")
        for pos, sector in sorted(sectors.items()):
            source = Path(tmp) / "sector"
            source.write_bytes(sector)
            run(
                io,
                "-f",
                "qcow2",
                "-c",
                f"write -q -s {source.relative_to(folder)} {pos} 512",
                "disk.qcow2",
            )
        run(image, "compare", "-f", "raw", "-F", "qcow2", raw, "disk.qcow2")
    return dict(before=original, after=KNOWN["trial"], changed_bytes=differences, sectors=len(sectors))
