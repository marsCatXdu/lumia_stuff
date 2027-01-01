"""Build an unsigned WP8.1 ARM-targeted HTML/WinRT application with Python 3."""

import base64
import hashlib
import ipaddress
import json
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"


def icon(w, h):
    pixels = bytearray()
    span = min(184, w, h)
    for y in range(h):
        pixels.append(0)
        for x in range(w):
            u = (x - w // 2) * 100 // span
            v = (y - h // 2) * 100 // span
            c = (8, 105, 87)
            if (
                abs(u) <= 33
                and abs(v) <= 23
                and (abs(u) >= 29 or abs(v) >= 19 or abs(3 * v - 10 + abs(u) * 2) <= 7)
            ):
                c = (255, 255, 255)
            if (u - 27) ** 2 + (v + 18) ** 2 <= 96:
                c = (8, 105, 87)
            if (u - 27) ** 2 + (v + 18) ** 2 <= 54:
                c = (136, 241, 201)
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
        + chunk(b"IHDR", struct.pack(">2I5B", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(pixels), 9))
        + chunk(b"IEND", b"")
    )


def xml(root):
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def package(destination=BUILD / "PocketInbox.appx", endpoint=None, ca=None):
    destination = Path(destination)
    destination.parent.mkdir(exist_ok=True, parents=True)
    files = {
        f.name: f.read_bytes()
        for f in sorted((ROOT / "src").iterdir())
        if f.is_file() and not f.name.startswith(".")
    }
    if endpoint is not None:
        ip, port = endpoint
        ip = str(ipaddress.IPv4Address(ip))
        if type(port) is not int or not 1 <= port <= 65535 or not ca:
            raise ValueError("Invalid private endpoint")
        files["endpoint.js"] = (
            "this.RelayEndpoint = " + json.dumps({"ip": ip, "port": port}) + ";\n"
        ).encode("ascii")
        files["RelayRoot.cer"] = ca
        marker = b"  <Capabilities>"
        ext = b"""  <Extensions>
    <Extension Category="windows.certificates">
      <Certificates>
        <Certificate StoreName="Root" Content="RelayRoot.cer"/>
        <TrustFlags ExclusiveTrust="true"/>
      </Certificates>
    </Extension>
  </Extensions>
"""
        if files["AppxManifest.xml"].count(marker) != 1:
            raise ValueError("Missing manifest insertion point")
        files["AppxManifest.xml"] = files["AppxManifest.xml"].replace(
            marker, ext + marker
        )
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
    for suffix, mime in [
        ("html", "text/html"),
        ("css", "text/css"),
        ("txt", "text/plain"),
        ("js", "application/javascript"),
        ("png", "image/png"),
    ]:
        ET.SubElement(types, "Default", Extension=suffix, ContentType=mime)
    if endpoint is not None:
        ET.SubElement(
            types, "Default", Extension="cer", ContentType="application/pkix-cert"
        )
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
    package()
    appx = BUILD / "PocketInbox.appx"
    print(hashlib.sha256(appx.read_bytes()).hexdigest(), appx.name)
