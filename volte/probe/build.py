"""Build the unsigned WP8.1 ARM app and earlier regression targets."""

import base64
import csv
import hashlib
import json
import os
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from itertools import product
from pathlib import Path

import ziglang

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
ZIG = Path(ziglang.__file__).with_name("zig.exe" if os.name == "nt" else "zig")


def tool(*args):
    subprocess.run([str(ZIG), *args], cwd=ROOT, check=True)


def compile_arm():
    BUILD.mkdir(exist_ok=True)
    # Compile in the same reference hashes used by the offline ARM tests.
    pins = json.loads((ROOT.parent / "replay/inputs.json").read_text())
    lines = []
    for name in ("WMRil", "qccium8960", "rilProxy"):
        digest = bytes.fromhex(pins[f"925sg/{name}.dll"]["sha256"])
        assert len(digest) == 32
        lines.append("{" + ",".join(map(str, digest)) + "},")
    (BUILD / "driver_hashes.inc").write_text("\n".join(lines) + "\n", encoding="ascii")
    with (ROOT.parent / "results/sha256.csv").open(newline="") as f:
        (modem,) = (row for row in csv.DictReader(f)
                    if row["sample"] == "925sg" and row["path"] == "/Windows/system32/qcdsp28960.mbn")
    digest = bytes.fromhex(modem["sha256"])
    assert len(digest) == 32 and int(modem["bytes"]) == 32980044
    (BUILD / "modem_hash.inc").write_text("{" + ",".join(map(str, digest)) + "}\n", encoding="ascii")
    digest = bytes.fromhex(pins["925sg/qcmbb8960.sys"]["sha256"])
    assert len(digest) == 32
    (BUILD / "mbb_hash.inc").write_text("{" + ",".join(map(str, digest)) + "}\n", encoding="ascii")
    for lib in ("kernelbase", "combase"):
        tool("dlltool", "-m", "arm", "-d", f"src/{lib}.def", "-l", f"build/{lib}.lib")
    # Keep earlier builds as regression targets. Only the current app is packaged.
    versions = {"Legacy": 3, "Status": 4, "Controls": 5, "Events": 6, "Catalog": 7, "Host": 8, "Routes": 9, "Profiles": 10, "Roles": 11, "Inventory": 12, "Radio": 13, "Card": 14, "Calls": 15, "Fields": 16, "Watch": 17, "Compare": 18, "Startup": 19, "Fallback": 20, "Links": 21, "Transport": 22, "Active": 23, "Trial": 24, "Embedded": 25, "IPv4": 26, "Samples": 27, "Only": 28, "Check": 29, "Secondary": 30, "Paired": 31, "HostPath": 32, "SocketOrder": 33, "Managed": 34, "CallWatch": 35, "LteTrial": 36, "International": 37, "Keypad": 38, "LastCall": 39, "ReadMode": 40, "": 41}
    for variant, phone in product(versions, (False, True)):
        version = versions[variant]
        if version >= 17 and not phone:
            # No standalone entry point without the explicit opt-in dialog.
            (BUILD / "LumiaQmiProbe.exe").unlink(missing_ok=True)
            continue
        flags = ["-DPHONE_APP"] if phone else []
        if version >= 4:
            flags.append(f"-DSTATUS_PROBE={version}")
        objects = []
        sources = ["platform", {7: "catalog", 8: "catalog", 9: "routes", 10: "routes", 11: "routes", 12: "inventory", 13: "radio", 14: "radio", 15: "radio", 16: "radio", 17: "catalog", 18: "catalog", 19: "status_pair", 20: "profiles", 21: "links", 22: "links", 23: "links", 24: "links", 25: "links", 26: "links", 27: "links", 28: "links", 29: "profile_check", 30: "secondary", 31: "paired", 32: "host_path", 33: "host_path", 34: "paired", 35: "call_watch", 36: "lte_trial", 37: "lte_trial", 38: "lte_trial", 39: "lte_trial", 40: "ims_registration", 41: "ims_registration"}.get(version, "probe")]
        if version in (10, 11, 12):
            sources.extend(["wds", "profiles" if version == 10 else "roles"])
        if version in (32, 33):
            sources.append("links")
        if version == 34:
            sources.append("managed")
        if version in (30, 31, 34):
            sources.extend(["links", "iptable"])
        if version in (27, 28):
            sources.append("status_pair")
        if version == 23:
            sources.extend(["status_pair", "active"])
        if version in (24, 25, 26, 27, 28):
            sources.extend(["session", "session_fields"])
        if version in (21, 22, 24, 25, 26, 27, 28):
            sources.append("iptable")
        if version in (40, 41):
            sources.append("ims_mode")
        if version in (38, 39):
            sources.append("pad")
        if version == 20:
            sources.extend(["wds", "compare_driver"])
        if version == 15:
            sources.extend(["calls", "compare_driver"])
        if version == 16:
            sources.extend(["fields", "compare_driver"])
        if version in (14, 15):
            sources.append("card")
        if version in (17, 18):
            sources.append("watch")
        if version == 19:
            sources.append("startup")
        if version == 18:
            sources.append("status_pair")
        if version == 8:
            sources.append("host")
        if version == 6:
            sources.append("events")
        if phone:
            sources.append("phone")
            if version in (3, 39):
                sources.append("history")
        for src in sources:
            path = "build/" + ("app_" if phone else "") + src + ".obj"
            # The IP Helper table reader uses the ARM Windows SDK declarations
            # bundled with Zig. Keep the existing MSVC target for the WP host.
            sdk = src in ("iptable", "host_path", "pad")
            includes = ["-isystem", str(ZIG.parent / "lib/libc/include/any-windows-any")] if sdk else []
            tool(
                "clang",
                "-target",
                "thumbv7-windows-gnu" if sdk else "thumbv7-windows-msvc",
                *includes,
                "-std=gnu11",
                "-Oz",
                "-Wall",
                "-Wextra",
                "-Werror",
                "-ffreestanding",
                "-fno-ident",
                *flags,
                "-c",
                "src/" + src + ".c",
                "-o",
                path,
            )
            objects.append(path)
        name = "LumiaQmiProbe" + variant + ("App" if phone else "")
        ui = (
            ["/appcontainer", "/subsystem:windows,6.03", "build/combase.lib"]
            if phone
            else ["/subsystem:console,6.03"]
        )
        tool(
            "lld-link",
            "/entry:start",
            "/machine:arm",
            "/nodefaultlib",
            "/osversion:6.3",
            "/timestamp:0",
            "/dynamicbase",
            "/nxcompat",
            "/out:build/" + name + ".exe",
            *ui,
            *objects,
            "build/kernelbase.lib",
        )


def icon(w, h):
    """Generate the four-bar tile and splash screen without external assets."""
    pixels = bytearray()
    side = min(w, h, 166)
    for y in range(h):
        pixels.append(0)
        for x in range(w):
            u = (x - w // 2) * 100 // side
            v = (y - h // 2) * 100 // side
            bar, px = divmod(u + 30, 16)
            color = (0, 85, 104)
            if 0 <= bar < 4 and px < 10 and 14 - 13 * bar <= v <= 25:
                color = (255, 255, 255) if bar < 3 else (96, 248, 215)
            pixels.extend(color)

    def chunk(tag, buf):
        return (
            struct.pack(">I", len(buf))
            + tag
            + buf
            + struct.pack(">I", zlib.crc32(tag + buf))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(pixels), 9))
        + chunk(b"IEND", b"")
    )


def xml(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def package():
    files = {
        "AppxManifest.xml": (ROOT / "src/AppxManifest.xml").read_bytes(),
        "LumiaQmiProbeApp.exe": (BUILD / "LumiaQmiProbeApp.exe").read_bytes(),
    }
    for name, dim in [
        ("Icon", 44),
        ("Tile", 150),
        ("Store", 50),
        ("Small", 71),
        ("Splash", 480),
    ]:
        files["Assets/" + name + ".png"] = icon(dim, 800 if name == "Splash" else dim)
    blockmap = ET.Element(
        "BlockMap",
        xmlns="http://schemas.microsoft.com/appx/2010/blockmap",
        HashMethod="http://www.w3.org/2001/04/xmlenc#sha256",
    )
    for name, data in files.items():
        file = ET.SubElement(
            blockmap,
            "File",
            Name=name.replace("/", "\\"),
            Size=str(len(data)),
            LfhSize=str(30 + len(name.encode())),
        )
        for i in range(0, len(data), 65536):
            block = hashlib.sha256(data[i : i + 65536]).digest()
            ET.SubElement(file, "Block", Hash=base64.b64encode(block).decode())
    files["AppxBlockMap.xml"] = xml(blockmap)
    types = ET.Element(
        "Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types"
    )
    for suffix, mime in [("exe", "application/x-msdownload"), ("png", "image/png")]:
        ET.SubElement(types, "Default", Extension=suffix, ContentType=mime)
    for name, kind in [("AppxBlockMap", "blockmap"), ("AppxManifest", "manifest")]:
        ET.SubElement(
            types,
            "Override",
            PartName="/" + name + ".xml",
            ContentType="application/vnd.ms-appx." + kind + "+xml",
        )
    files["[Content_Types].xml"] = xml(types)
    with zipfile.ZipFile(BUILD / "LumiaQmiProbe.appx", "w") as appx:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 32
            appx.writestr(info, data, compress_type=zipfile.ZIP_STORED)


if __name__ == "__main__":
    compile_arm()
    package()
    for name in ["LumiaQmiProbeApp.exe", "LumiaQmiProbe.appx"]:
        print(hashlib.sha256((BUILD / name).read_bytes()).hexdigest(), name)
