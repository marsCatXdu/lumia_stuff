"""Build the unsigned WP8.1 ARM policy reader, adapted from volte/probe."""

import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

import ziglang

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
ZIG = Path(ziglang.__file__).with_name("zig.exe" if os.name == "nt" else "zig")


def tool(*args):
    subprocess.run([str(ZIG), *args], cwd=ROOT, check=True)


def setting_header():
    """Compile one timer setting into the reader. No lookup UI or remote input."""
    config = ROOT / "setting.local.json"
    if not config.exists():
        config = ROOT / "setting.example.json"
        print("Building for the synthetic example. Supply setting.local.json for a device test.")
    setting = json.loads(config.read_text(encoding="utf-8-sig"))
    key, name = setting["key"], setting["value"]
    if not isinstance(key, str) or not isinstance(name, str):
        raise TypeError("Expected string key and value name")
    components = key.split("\\")
    if (
        len(components) < 2
        or components[0] != "SOFTWARE"
        or len(key) > 240
        or len(name) > 64
        or not all(
            re.fullmatch(r"[A-Za-z0-9 _.-]+", s) and s.strip(" .") for s in [*components, name]
        )
    ):
        raise ValueError("Use an HKLM SOFTWARE subkey and a short ASCII value name")
    # Only ASCII identifiers and path separators reach the generated C.
    return (
        f"static const Wide key_path[] = L{json.dumps(key)};\n"
        f"static const Wide value_name[] = L{json.dumps(name)};\n"
    )


def compile_arm():
    BUILD.mkdir(exist_ok=True)
    (BUILD / "setting.h").write_bytes(setting_header().encode("ascii"))
    for lib in ("kernelbase", "combase"):
        tool("dlltool", "-m", "arm", "-d", f"src/{lib}.def", "-l", f"build/{lib}.lib")
    tool(
        "clang",
        "-target",
        "thumbv7-windows-msvc",
        "-std=gnu11",
        "-Oz",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-ffreestanding",
        "-Ibuild",
        "-fno-ident",
        "-c",
        "src/phone.c",
        "-o",
        "build/phone.obj",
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
        "/appcontainer",
        "/subsystem:windows,6.03",
        "/out:build/LumiaPolicyReader.exe",
        "build/phone.obj",
        "build/kernelbase.lib",
        "build/combase.lib",
    )


def icon(w, h):
    """Generate the clock tile and splash screen without external assets."""
    pixels = bytearray()
    side = min(w, h, 166)
    for y in range(h):
        pixels.append(0)
        for x in range(w):
            u = (x - w // 2) * 100 // side
            v = (y - h // 2) * 100 // side
            color = (7, 61, 82)
            r2 = u * u + v * v
            if 30**2 <= r2 <= 35**2 or (abs(u) <= 2 and -22 <= v <= 0):
                color = (255, 255, 255)
            if (0 <= u <= 16 and abs(v - u // 2) <= 2) or r2 <= 12:
                color = (74, 236, 207)
            pixels.extend(color)

    def chunk(tag, buf):
        return struct.pack(">I", len(buf)) + tag + buf + struct.pack(">I", zlib.crc32(tag + buf))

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
        "LumiaPolicyReader.exe": (BUILD / "LumiaPolicyReader.exe").read_bytes(),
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
    with zipfile.ZipFile(BUILD / "LumiaPolicyReader.appx", "w") as appx:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 32
            appx.writestr(info, data, compress_type=zipfile.ZIP_STORED)


if __name__ == "__main__":
    compile_arm()
    package()
    name = "LumiaPolicyReader.appx"
    print(hashlib.sha256((BUILD / name).read_bytes()).hexdigest(), name)
