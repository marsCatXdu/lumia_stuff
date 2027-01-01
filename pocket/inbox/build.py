"""Build an unsigned WP8.1 ARM-targeted native C++/XAML application with Python 3."""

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


def icon(w, h, *, transparent=False):
    # Let the phone draw the accent behind the envelope, including the cutout
    # around the notification dot. The splash and store artwork stay opaque.
    background = (0, 0, 0, 0) if transparent else (0, 0, 0)
    foreground = (255, 255, 255, 255) if transparent else (255, 255, 255)
    pixels = bytearray()
    span = min(184, w, h)
    for y in range(h):
        pixels.append(0)
        for x in range(w):
            u = (x - w // 2) * 100 // span
            v = (y - h // 2) * 100 // span
            c = background
            if (
                abs(u) <= 33
                and abs(v) <= 23
                and (abs(u) >= 29 or abs(v) >= 19 or abs(3 * v - 10 + abs(u) * 2) <= 7)
            ):
                c = foreground
            if (u - 27) ** 2 + (v + 18) ** 2 <= 96:
                c = background
            if (u - 27) ** 2 + (v + 18) ** 2 <= 54:
                c = foreground
            pixels.extend(c)

    def chunk(tag, buf):
        return (
            struct.pack(">I", len(buf))
            + tag
            + buf
            + struct.pack(">I", zlib.crc32(tag + buf))
        )

    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(
            b"IHDR", struct.pack(">2I5B", w, h, 8, 6 if transparent else 2, 0, 0, 0)
        )
        + chunk(b"IDAT", zlib.compress(bytes(pixels), 9))
        + chunk(b"IEND", b"")
    )


def xml(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


ZIG = Path(ziglang.__file__).with_name("zig.exe" if os.name == "nt" else "zig")
TEMPLATE = ROOT / "updater" / "PocketInbox-0.3.17.appx"


def tool(*args):
    subprocess.run([str(ZIG), *args], cwd=ROOT, check=True)


def compile_arm():
    BUILD.mkdir(exist_ok=True)
    with open(BUILD / "xaml.h", "w", encoding="ascii") as f:
        for x in sorted((ROOT / "src").glob("*.xaml")):
            ET.parse(x)
            text = x.read_text(encoding="utf-8")
            if x.stem in ("Tabs", "SafeActions"):
                continue
            if x.stem == "Home":
                tabs = (ROOT / "src" / "Tabs.xaml").read_text(encoding="utf-8")
                basic = (
                    text[: text.index("<Pivot ")]
                    + tabs
                    + text[text.index("</Pivot>") + 8 :]
                )
                # Preserve the working 0.3.2 layout as an independent error path.
                # A failure to resolve a style or load an AppBarButton must not
                # leave the next launch dependent on that same control.
                safe = (ROOT / "src" / "SafeActions.xaml").read_text(encoding="utf-8")
                start = basic.index('<StackPanel x:Name="Actions"')
                end = basic.index("</StackPanel>", start) + len("</StackPanel>")
                basic = basic[:start] + safe + basic[end:]
                # Keep the recovery layout independent of the phone picker.
                start = basic.index('<ComboBox x:Name="TileFont"')
                end = basic.index("</ComboBox>", start) + len("</ComboBox>")
                basic = (
                    basic[:start]
                    + '<ToggleSwitch x:Name="TileFont" Header="use local tile font"/>'
                    + '<TextBlock Text="Turn off to use Segoe WP." FontSize="15" '
                    + 'Foreground="#BDBDBD" Margin="0,0,0,12"/>'
                    + basic[end:]
                )
                basic = (
                    basic[: basic.index("<Grid.Resources>")]
                    + basic[
                        basic.index("</Grid.Resources>") + len("</Grid.Resources>") :
                    ]
                )
                basic = basic.replace(
                    ' ItemContainerStyle="{StaticResource InboxRow}"', ""
                )
                ET.fromstring(basic)
                print("static const W BasicXml[]=L" + json.dumps(basic) + ";", file=f)
            print(
                "static const W " + x.stem + "Xml[]=L" + json.dumps(text) + ";", file=f
            )
    for lib in ("kernelbase", "combase", "dwrite"):
        tool("dlltool", "-m", "arm", "-d", f"src/{lib}.def", "-l", f"build/{lib}.lib")
    for unit in (
        "data",
        "platform",
        "tile",
        "tilefont",
        "worker",
        "ui",
        "ink",
        "dwrite_abi",
    ):
        # Zig bundles the Windows SDK interface declarations as MinGW headers.
        # Only this C-linkage translation unit needs their target macros.
        dwrite = unit == "dwrite_abi"
        tool(
            "clang",
            "-target",
            "thumbv7-windows-gnu" if dwrite else "thumbv7-windows-msvc",
            *(
                ["-isystem", str(ZIG.parent / "lib/libc/include/any-windows-any")]
                if dwrite
                else []
            ),
            "-std=c++17",
            "-O2" if unit in ("ink", "tilefont") else "-Oz",
            "-ffreestanding",
            "-fno-ident",
            "-fno-builtin",
            "-fno-exceptions",
            "-fno-rtti",
            "-fno-stack-protector",
            "-fno-threadsafe-statics",
            "-ffunction-sections",
            "-fdata-sections",
            "-Wall",
            "-Wextra",
            "-Wno-missing-field-initializers",
            "-Ibuild",
            "-isystem",
            str(ZIG.parent / "lib" / "include"),
            "-c",
            f"src/{unit}.cpp",
            "-o",
            f"build/{unit}.obj",
        )
    link = [
        "lld-link",
        "/machine:arm",
        "/nodefaultlib",
        "/osversion:6.3",
        "/timestamp:0",
        "/dynamicbase",
        "/nxcompat",
        "/appcontainer",
        "/subsystem:windows,6.03",
        "/opt:ref",
        "build/combase.lib",
    ]
    # DirectWrite lives behind a separately activated WinRT component. Neither
    # the application nor its one-minute task needs it at process startup.
    tool(
        *link,
        "/dll",
        "/noentry",
        "/base:0x20000000",
        "/out:build/TileInk.dll",
        "build/ink.obj",
        "build/dwrite_abi.obj",
        "build/dwrite.lib",
        "/export:DllGetActivationFactory",
        "/export:DllCanUnloadNow",
    )
    link.extend(
        [
            "build/data.obj",
            "build/platform.obj",
            "build/tile.obj",
            "build/tilefont.obj",
            "build/kernelbase.lib",
        ]
    )
    tool(
        *link,
        "/dll",
        "/noentry",
        "/out:build/Sync.dll",
        "build/worker.obj",
        "/export:DllGetActivationFactory",
        "/export:DllCanUnloadNow",
    )
    tool(*link, "/entry:start", "/out:build/PocketInbox.exe", "build/ui.obj")


def package(destination=TEMPLATE):
    files = {
        "AppxManifest.xml": (ROOT / "src" / "AppxManifest.xml").read_bytes(),
        "endpoint.txt": b"unconfigured\n",
        "PocketInbox.exe": (BUILD / "PocketInbox.exe").read_bytes(),
        "Sync.dll": (BUILD / "Sync.dll").read_bytes(),
        "TileInk.dll": (BUILD / "TileInk.dll").read_bytes(),
    }
    for name, width, height in [
        ("Icon", 44, 44),
        ("Tile", 150, 150),
        ("Wide", 310, 150),
        ("Store", 50, 50),
        ("Small", 71, 71),
        ("Splash", 480, 800),
    ]:
        files["Assets/" + name + ".png"] = icon(
            width, height, transparent=name in ("Icon", "Small", "Tile", "Wide")
        )
    # Font pages are independent, read-only assets so an ARM timer task
    # does not need to read or decode an entire CJK font for a few rows.
    font = (ROOT / "src/TileFont.dat").read_bytes()
    cursor = 0
    while cursor < len(font):
        index, length = struct.unpack_from("<HH", font, cursor)
        cursor += 4
        name = f"Assets/pf{index:04x}.bin"
        if name in files or not 256 <= length <= 40000 or cursor + length > len(font):
            raise ValueError("Invalid or duplicate font page")
        files[name] = font[cursor : cursor + length]
        cursor += length
    files["Assets/TileFont-Licenses.txt"] = (
        ROOT / "src/TileFont-Licenses.txt"
    ).read_bytes()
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
    for suffix, mime in [
        ("exe", "application/x-msdownload"),
        ("dll", "application/x-msdownload"),
        ("txt", "text/plain"),
        ("png", "image/png"),
        ("bin", "application/octet-stream"),
    ]:
        ET.SubElement(types, "Default", Extension=suffix, ContentType=mime)
    for name, kind in [("AppxBlockMap", "blockmap"), ("AppxManifest", "manifest")]:
        ET.SubElement(
            types,
            "Override",
            PartName="/" + name + ".xml",
            ContentType="application/vnd.ms-appx." + kind + "+xml",
        )
    files["[Content_Types].xml"] = xml(types)
    with zipfile.ZipFile(destination, "w") as appx:
        for name, data in files.items():
            info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
            info.create_system = 0
            info.external_attr = 32
            appx.writestr(info, data, compress_type=zipfile.ZIP_STORED)


if __name__ == "__main__":
    compile_arm()
    package()
    h = hashlib.sha256(TEMPLATE.read_bytes()).hexdigest().upper()
    code = ROOT / "updater" / "Package.cs"
    code.write_text(
        re.sub(
            'IncludedHash = "[A-F0-9]+"', 'IncludedHash = "' + h + '"', code.read_text()
        )
    )
    print(h, TEMPLATE.name)
