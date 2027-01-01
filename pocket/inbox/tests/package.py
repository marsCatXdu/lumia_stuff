"""Check native app identity, app-container PE images, block map and personalized copies."""

import base64
import hashlib
import sys
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path
import pefile

root = Path(__file__).resolve().parents[1]
template = root / "updater" / "PocketInbox-0.3.17.appx"


def check_transparent_logo(png, width, height):
    # The build emits a single IDAT with unfiltered, 8-bit RGBA scanlines.
    assert png[:8] == bytes.fromhex("89504e470d0a1a0a")
    assert tuple(int.from_bytes(png[i : i + 4], "big") for i in (16, 20)) == (
        width,
        height,
    )
    assert png[24:29] == bytes((8, 6, 0, 0, 0)) and png[37:41] == b"IDAT"
    size = int.from_bytes(png[33:37], "big")
    pixels = zlib.decompress(png[41 : 41 + size])
    stride = 1 + 4 * width
    assert len(pixels) == height * stride
    colors = set()
    for offset in range(0, len(pixels), stride):
        row = pixels[offset : offset + stride]
        assert row[0] == 0 and row[4] == row[-1] == 0
        colors.update(row[i : i + 4] for i in range(1, stride, 4))
    assert colors == {bytes(4), b"\xff" * 4}, (
        "Expected a white glyph on a transparent background"
    )


def check(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        names = z.namelist()
        assert len(names) == len(set(names))
        assert not any(
            n.lower().endswith((".html", ".htm", ".js", ".css", ".xap")) for n in names
        )
        app = ET.fromstring(z.read("AppxManifest.xml"))
        identity = app.find("{*}Identity")
        assert (
            identity.get("Name") == "PocketBridge.LumiaInbox"
            and identity.get("Publisher") == "CN=PocketBridge"
        )
        assert (
            identity.get("Version") == "0.3.17.0"
            and identity.get("ProcessorArchitecture") == "arm"
        )
        assert (
            app.find("{*}PhoneIdentity").get("PhoneProductId")
            == "97a29cc7-e525-4d98-a86a-0e801d3882c3"
        )
        assert app.find(".//{*}Application").attrib == dict(
            Id="App", Executable="PocketInbox.exe", EntryPoint="PocketInbox.App"
        )
        visual = app.find(".//{*}VisualElements")
        assert visual.get("ToastCapable") == "true"
        assert visual.get("BackgroundColor") == "transparent"
        assert visual.get("ForegroundText") == "light"
        assert visual.get("Square44x44Logo") == r"Assets\Icon.png"
        assert visual.get("Square150x150Logo") == r"Assets\Tile.png"
        assert visual.find("{*}SplashScreen").get("BackgroundColor") == "#000000"
        assert z.read("Assets/Splash.png")[25] == 2
        default_tile = app.find(".//{*}DefaultTile")
        assert default_tile.get("Wide310x150Logo") == r"Assets\Wide.png"
        assert default_tile.get("Square71x71Logo") == r"Assets\Small.png"
        for icon, dims in (
            ("Icon", (44, 44)),
            ("Tile", (150, 150)),
            ("Wide", (310, 150)),
            ("Small", (71, 71)),
        ):
            check_transparent_logo(z.read("Assets/" + icon + ".png"), *dims)
        assert app.find(".//{*}BackgroundTasks/{*}Task").get("Type") == "timer"
        assert app.find(".//{*}InProcessServer/{*}Path").text == "Sync.dll"
        assert (
            app.find(".//{*}ActivatableClass").get("ActivatableClassId")
            == "PocketInbox.Sync"
        )
        assert [c.get("Name") for c in app.findall(".//{*}Capability")] == [
            "internetClient"
        ]
        assert len(app.findall("{*}Extensions")) == 1
        if "RelayRoot.cer" in names:
            assert app.find(".//{*}Certificate").attrib == {
                "StoreName": "Root",
                "Content": "RelayRoot.cer",
            }
            assert app.find(".//{*}TrustFlags").get("ExclusiveTrust") == "true"
        else:
            assert z.read("endpoint.txt").strip() == b"unconfigured"
        blockmap = ET.fromstring(z.read("AppxBlockMap.xml"))
        assert {entry.get("Name").replace("\\", "/") for entry in blockmap} == set(
            names
        ) - {"AppxBlockMap.xml", "[Content_Types].xml"}
        for entry in blockmap:
            name = entry.get("Name").replace("\\", "/")
            info = z.getinfo(name)
            assert info.compress_type == 0 and not info.extra
            assert 30 + len(name) == int(entry.get("LfhSize"))
            data = z.read(name)
            assert len(data) == int(entry.get("Size"))
            assert [b.get("Hash") for b in entry] == [
                base64.b64encode(hashlib.sha256(data[i : i + 65536]).digest()).decode()
                for i in range(0, len(data), 65536)
            ]
        servers = app.findall(".//{*}InProcessServer")
        assert {
            x.find("{*}Path").text: x.find("{*}ActivatableClass").get(
                "ActivatableClassId"
            )
            for x in servers
        } == {"Sync.dll": "PocketInbox.Sync", "TileInk.dll": "PocketInbox.TileInk"}
        with zipfile.ZipFile(template) as original:
            assert original.read("TileInk.dll") == z.read("TileInk.dll")
        ink = pefile.PE(data=z.read("TileInk.dll"))
        assert (
            ink.FILE_HEADER.Machine == 0x1C4
            and ink.OPTIONAL_HEADER.DllCharacteristics & 0x1000
        )
        assert {
            d.dll.upper(): {i.name for i in d.imports}
            for d in ink.DIRECTORY_ENTRY_IMPORT
        } == {
            b"COMBASE.DLL": {b"WindowsCreateString", b"WindowsGetStringRawBuffer"},
            b"DWRITE.DLL": {b"DWriteCreateFactory"},
        }
        assert {e.name for e in ink.DIRECTORY_ENTRY_EXPORT.symbols} == {
            b"DllGetActivationFactory",
            b"DllCanUnloadNow",
        }
        for name in ("PocketInbox.exe", "Sync.dll"):
            data = z.read(name)
            assert "tileInk.".encode("utf-16le") not in data
            with zipfile.ZipFile(template) as original:
                assert original.read(name) == data
            for symbol in (
                "Windows.UI.Notifications.TileUpdateManager",
                "Windows.UI.Notifications.BadgeUpdateManager",
                "PocketInbox.TileInk",
                "tile-ink-v1.guard",
                "tileLocalFont",
                "TileWide310x150Image",
                "TileSquare150x150Image",
                "TileSquare71x71Image",
                "ms-appdata:///local/",
                "TileSquare150x150Text03",
                "TileWide310x150Text05",
            ):
                assert symbol.encode("utf-16le") in data
            assert (
                "Windows.UI.Notifications.BadgeNotification".encode("utf-16le")
                not in data
            )
            p = pefile.PE(data=data)
            assert (
                p.FILE_HEADER.Machine == 0x1C4
                and p.OPTIONAL_HEADER.DllCharacteristics & 0x1000
            )
            assert (
                p.OPTIONAL_HEADER.MajorSubsystemVersion == 6
                and p.OPTIONAL_HEADER.MinorSubsystemVersion == 3
            )
            assert {d.dll.upper() for d in p.DIRECTORY_ENTRY_IMPORT} == {
                b"COMBASE.DLL",
                b"KERNELBASE.DLL",
            }
            # Limit process-start imports to symbols used by the verified Timer Trace package.
            supported = {
                b"KERNELBASE.DLL": set(
                    "ExitProcess CloseHandle CreateFileW GetFileSize GetLastError GetSystemTime GetTickCount ReadFile Sleep WriteFile".split()
                ),
                b"COMBASE.DLL": set(
                    "RoActivateInstance RoGetActivationFactory RoInitialize RoUninitialize WindowsCreateString WindowsDeleteString WindowsGetStringRawBuffer".split()
                ),
            }
            for module in p.DIRECTORY_ENTRY_IMPORT:
                assert {imp.name.decode() for imp in module.imports} <= supported[
                    module.dll.upper()
                ]
            if name == "Sync.dll":
                assert {e.name for e in p.DIRECTORY_ENTRY_EXPORT.symbols} == {
                    b"DllGetActivationFactory",
                    b"DllCanUnloadNow",
                }
            else:
                assert p.OPTIONAL_HEADER.AddressOfEntryPoint
                for xtype in (
                    "Windows.UI.Xaml.Markup.XamlReader",
                    "<Pivot ",
                    'x:Name="LastSync"',
                    'x:Name="LiveTile"',
                    'Background="#FF000000"',
                    'x:Name="InboxTitle"',
                    '<Pivot x:Name="Hub" Title="POCKET INBOX"',
                    "<Storyboard ",
                    "Windows.UI.Xaml.Media.PlaneProjection",
                    'Storyboard.TargetProperty="RotationY"',
                    'Storyboard.TargetProperty="Opacity"',
                    "<AppBarButton ",
                    "Windows.UI.ViewManagement.StatusBar",
                    "HorizontalContentAlignment",
                    "ItemContainerStyle",
                    "<Button ",
                    "<Grid ",
                    "TabAll",
                    "<ListView ",
                ):
                    assert xtype.encode("utf-16le") in data
                for removed in (
                    "WebView",
                    "<Page ",
                    "<CommandBar ",
                    "Windows.UI.Xaml.Controls.Frame",
                ):
                    assert removed.encode("utf-16le") not in data
        print("PASS native app package", path.name)


check(template)
for arg in sys.argv[1:]:
    check(Path(arg))
