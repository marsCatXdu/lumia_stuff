#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare a private FFU, branch a powered-off guest or run a WP8.1 ARM guest on Linux."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess as sp
import sys
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import timers

ROOT = Path(__file__).resolve().parent
BIN = ROOT / "bin"
STATE = Path(os.getenv("WP81_STATE", ROOT / "state")).resolve()
MODELS = json.loads((ROOT / "models.json").read_text())
sys.path.insert(0, str(ROOT / "src/emulator/lumia820"))
sys.path.insert(0, str(ROOT / "src/tests"))
import phone_pipe
import prepare_ssdt
import unpack_ffu

FW = {
    "QEMU_EFI-qcdx.fd": "f415ce65110f8041b2cca777895b6132d5d03dc1f8a741aff6436f5ddba941a6",
    "nvram.fd": "22c5935029a0ab3e98d5457b5769d3f44775a9844e4a0cbc081157a3cca63f0c",
}


def sha(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def save(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n")


def folder(model, name):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,39}", name):
        raise ValueError("Invalid guest name. Use 1-40 letters, numbers, underscores or hyphens.")
    return STATE / model / "runs" / name


@contextmanager
def stage(dest):
    if dest.exists():
        raise ValueError(f"Already exists: {dest}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=dest.parent) as tmp:
        yield Path(tmp)
        Path(tmp).rename(dest)


@contextmanager
def offline(run):
    with (run / "lock").open("a") as stream:
        try:
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Guest in use. Shut it down before changing its disk.") from None
        yield


def prepare(model, ffu, firmware):
    spec = MODELS[model]
    if ffu.stat().st_size != spec["bytes"] or sha(ffu) != spec["sha256"]:
        raise ValueError("Expected " + spec["source"].split("/")[-1] + " with the pinned SHA-256")
    with stage(STATE / model / "base") as base:
        for name, expected in FW.items():
            dst = base / name
            shutil.copyfile(firmware / name, dst)
            if sha(dst) != expected:
                raise ValueError(f"Wrong firmware input: {name}")
        disk = base / "disk.raw"
        report = unpack_ffu.unpack(ffu, disk, spec["platform"])
        if report["input_sha256"] != spec["sha256"]:
            raise ValueError("FFU changed during extraction")
        (part,) = [p for p in report["primary_gpt"]["partitions"] if p["name"] == "MainOS"]
        sector = report["sector_bytes"]
        main = [part["start_lba"] * sector, (part["end_lba"] + 1 - part["start_lba"]) * sector]
        prepare_ssdt.build(disk, base / "display.aml", model)
        results = dict(
            ffu_sha256=report["input_sha256"],
            platform=report["platform"],
            verified_chunks=report["verified_chunk_hashes"],
            main=main,
            table_sha256=sha(base / "display.aml"),
            timers=timers.inspect(disk, main)[0],
        )
        results["stock_match"] = results["timers"] == timers.KNOWN["stock"]
        save(base / "gpt.json", report)
        save(base / "audit.json", results)
        for item in base.iterdir():
            item.chmod(0o444)
        print(json.dumps(results, indent=2))


def branch(model, name, parent=None, trial=False):
    base = STATE / model / "base"
    dest = folder(model, name)
    audit = json.loads((base / "audit.json").read_text())
    if trial and not audit["stock_match"]:
        raise ValueError("DLL mismatch")
    old = folder(model, parent) if parent else base
    old_disk = old / ("disk.qcow2" if parent else "disk.raw")
    with offline(old), stage(dest) as new:
        previous = json.loads((old / "run.json").read_text()) if parent else {}
        if trial and previous.get("trial"):
            raise ValueError("Parent already has the trial")
        if parent:
            # Protect a shared ancestor from accidental later writes.
            (old / "sealed").touch()
        backing = os.path.relpath(old_disk, new)
        sp.run(
            [
                BIN / "qemu-img",
                "create",
                "-q",
                "-f",
                "qcow2",
                "-F",
                "qcow2" if parent else "raw",
                "-b",
                backing,
                "disk.qcow2",
            ],
            cwd=new,
            check=True,
        )
        shutil.copyfile(old / "nvram.fd", new / "nvram.fd")
        info = dict(model=model, parent=parent, trial=trial or previous.get("trial", False))
        if previous.get("panel"):
            info["panel"] = previous["panel"]
        if trial:
            info["verification"] = timers.apply_trial(new, audit["main"])
        save(new / "run.json", info)
        print(json.dumps(info, indent=2))


def command(model, panel):
    # Based on YZune's 820-wp81 profile. QCDX scanout is a separate QEMU console.
    spec = MODELS[panel]
    width, height = spec["width"], spec["height"]
    table = f"../../../{panel}/base/display.aml"
    machine = (
        "virt,winrt=on,highmem=off,gic-version=2,spcr=off,winrt-sp804=off,"
        "winrt-qcom-timer=on,winrt-qfprom-probe=on,winrt-sdhci-dma=on,"
        "winrt-qcdx-probe=on,winrt-qcom-cypress-touch=on,winrt-qcdx-ssdt=" + table
    )
    args = [
        BIN / "qemu-system-arm",
        "-L",
        BIN / "pc-bios",
        "-name",
        "Lumia " + model,
        "-M",
        machine,
        "-cpu",
        "cortex-a15",
        "-accel",
        "tcg,thread=single",
        "-smp",
        "1",
        "-m",
        "1G",
        "-bios",
        "../../base/QEMU_EFI-qcdx.fd",
        "-drive",
        "if=pflash,unit=1,format=raw,file=nvram.fd",
        "-rtc",
        "base=2014-08-15T12:00:00,clock=vm",
        "-drive",
        "if=sd,file=disk.qcow2,format=qcow2",
        "-device",
        f"VGA,xres={width},yres={height},width-mm=60,height-mm=100",
        "-object",
        "rng-builtin,id=host-rng",
        "-device",
        "virtio-rng-device,rng=host-rng",
        "-nic",
        "none",
        "-serial",
        "file:serial.log",
        "-display",
        "none",
        "-monitor",
        "none",
        "-qmp",
        "pipe:qmp",
        "-pidfile",
        "qemu.pid",
        "-no-shutdown",
    ]
    for prop in (
        "boot-lcdc=on",
        "gpu-chip-id=0x02020500",
        f"boot-width={width}",
        f"boot-height={height}",
    ):
        args.extend(["-global", "qcom-mdp4-probe." + prop])
    for prop in (
        "hid-over-i2c=on",
        "x-offset=0",
        "y-offset=0",
        "invert-y=off",
        f"max-x={width - 1}",
        f"max-y={height - 1}",
    ):
        args.extend(["-global", "qcom-msm8660-input." + prop])
    return args


def boot(model, name, panel=None):
    run = folder(model, name)
    with offline(run):
        if (run / "sealed").exists():
            raise ValueError("This guest has children. Create a new child to boot it.")
        info = json.loads((run / "run.json").read_text())
        panel = panel or info.get("panel", model)
        if not (STATE / panel / "base/display.aml").is_file():
            raise ValueError("Missing panel AML")
        save(run / "run.json", info | dict(panel=panel))
        phone_pipe.create(run / "qmp")
        print("Starting", run, flush=True)
        with (run / "qemu.log").open("a") as log:
            status = sp.run(command(model, panel), cwd=run, stderr=log).returncode
        (run / "qemu.pid").unlink(missing_ok=True)
        if status:
            message = (run / "qemu.log").read_text(errors="replace")[-1600:]
            raise SystemExit(f"QEMU exited with status {status}. {message}")


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    actions = ap.add_subparsers(dest="action", required=True)
    prep = actions.add_parser("prepare")
    create = actions.add_parser("new")
    start = actions.add_parser("boot")
    for group in (prep, create, start):
        group.add_argument("model", choices=MODELS)
        if group is not prep:
            group.add_argument("name")
    prep.add_argument("ffu", type=Path)
    prep.add_argument("firmware", type=Path, help="Directory containing both QCDX .fd files")
    create.add_argument("--parent", help="Powered-off source. Branching seals it against writes.")
    create.add_argument(
        "--trial", action="store_true", help="Reconstruct the known 19-byte trial on the child"
    )
    start.add_argument("--panel", choices=MODELS, help="Experimental display profile override")
    a = ap.parse_args()
    if a.action == "prepare":
        prepare(a.model, a.ffu, a.firmware)
    elif a.action == "new":
        branch(a.model, a.name, a.parent, a.trial)
    else:
        boot(a.model, a.name, a.panel)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sp.CalledProcessError) as exc:
        sys.exit(str(exc))
