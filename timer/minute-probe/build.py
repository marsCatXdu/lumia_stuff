"""Build the Windows Phone Silverlight XAP from source. Python 3.8 or newer."""
from pathlib import Path
import argparse
import hashlib
import os
import shutil
import subprocess
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

ROOT = Path(__file__).resolve().parent
WORK = ROOT / ".work"
OUT = ROOT / "out"
ISO = ("https://download.microsoft.com/download/9/3/8/"
       "938A5074-461F-4E3D-89F4-5CE2F42C1E36/wpsdkv80_enu1.iso")
# ISO 9660 entry /packages/MobileTools/wpsdkcore/WPSDK_en.cab, English SDK 8.0.
START, LENGTH = 1306689536, 40163652
SHA256 = "aa30dec542aa12bc40fa1a92c6b7765dfe5678b407d9539b2fde6bcf78061675"
REFS = ["mscorlib.dll", "System.dll", "System.Core.dll", "System.Net.dll",
        "System.Windows.dll", "Microsoft.Phone.dll"]
SCHEMAS = {"ManifestSchema.xsd": "WP80ManifestSchema",
           "YamanoteCommonTypes.xsd": "WP80CommonTypes", "ShellTokens.xsd": "WP80ShellTokens"}


def digest(f):
    return hashlib.sha256(f.read_bytes()).hexdigest()


def run(*cmd):
    subprocess.run([str(c) for c in cmd], check=True, cwd=ROOT)


def references(cab=None):
    cache = WORK / "WPSDK_en.cab" if cab is None else Path(cab).resolve()
    if not cache.exists() and cab is None:
        byte_range = "bytes=%d-%d" % (START, START + LENGTH - 1)
        req = urllib.request.Request(ISO, headers={"Range": byte_range, "Accept-Encoding": "identity"})
        print("Retrieving 40.2 MB from the Microsoft SDK ISO...", flush=True)
        with urllib.request.urlopen(req, timeout=120) as response:
            if response.status != 206 or not response.headers.get("Content-Range", "").startswith(
                    "bytes %d-%d/" % (START, START + LENGTH - 1)):
                raise RuntimeError("The server did not supply the requested SDK range. See README.md.")
            data = response.read(LENGTH + 1)
        if len(data) != LENGTH or hashlib.sha256(data).hexdigest() != SHA256:
            raise RuntimeError("The SDK download differs from the pinned English release.")
        cache.write_bytes(data)
    if cache.stat().st_size != LENGTH or digest(cache) != SHA256:
        raise RuntimeError("Wrong SDK CAB. Expected packages/MobileTools/wpsdkcore/WPSDK_en.cab.")
    ref = WORK / "wp80"
    ref.mkdir(exist_ok=True)
    mapping = {name: "REFASM_" + name.upper().replace(".", "_") +
               ".CACC910A_708E_42B4_AAFA_C07F28123076" for name in REFS}
    mapping.update(SCHEMAS)
    with tempfile.TemporaryDirectory(dir=WORK) as t:
        if os.name == "nt":
            run(Path(os.environ["SystemRoot"]) / "System32" / "expand.exe", cache, "-F:*", t)
        else:
            for pat in ("REFASM_*_DLL.*", "WP80*"):
                run("cabextract", "-q", "-d", t, "-F", pat, cache)
        files = {p.name.lower(): p for p in Path(t).iterdir()}
        for name, original in mapping.items():
            shutil.copyfile(files[original.lower()], ref / name)
    return ref


def compilers():
    if os.name == "nt":
        compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
        return [os.environ.get("WP_CSC", str(compiler)), "-nologo", "-langversion:5"], []
    return ["mcs", "-langversion:5"], ["mono"]


def compile_sources(ref):
    compiler, runtime = compilers()
    for tool, params in [
        ("CheckManifest", [ref / "ManifestSchema.xsd", "Phone/WMAppManifest.xml"]),
        ("PackXaml", [WORK / "MinuteProbe.g.resources", "Phone/App.xaml", "Phone/MainPage.xaml"]),
    ]:
        target = WORK / (tool + ".exe")
        run(*compiler, "-out:" + str(target), "tools/" + tool + ".cs")
        run(*runtime, target, *params)
    phone = compiler + ["-noconfig", "-nostdlib", "-platform:anycpu", "-target:library", "-optimize+",
                        "-define:TRACE;WINDOWS_PHONE;SILVERLIGHT", "-warnaserror+"]
    phone.extend("-r:" + str(ref / f) for f in REFS)
    agent = WORK / "MinuteAgent.dll"
    run(*phone, "-out:" + str(agent), *sorted((ROOT / "MinuteAgent").glob("*.cs")))
    run(*phone, "-out:" + str(WORK / "MinuteProbe.dll"), "-r:" + str(agent),
        "-resource:" + str(WORK / "MinuteProbe.g.resources") + ",MinuteProbe.g.resources",
        *sorted((ROOT / "Phone").glob("*.cs")))


def package():
    files = {"AppManifest.xaml": ROOT / "Phone/AppManifest.xaml",
             "WMAppManifest.xml": ROOT / "Phone/WMAppManifest.xml",
             "MinuteProbe.dll": WORK / "MinuteProbe.dll", "MinuteAgent.dll": WORK / "MinuteAgent.dll"}
    for name in ("Icon", "Small", "Medium"):
        files["Assets/" + name + ".png"] = ROOT / "Phone/Assets" / (name + ".png")
    xap = OUT / "MinuteProbe.xap"
    with zipfile.ZipFile(xap, "w", zipfile.ZIP_DEFLATED) as z:
        for fn, path in files.items():
            item = zipfile.ZipInfo(fn, (2026, 12, 30, 0, 0, 0))
            item.create_system = 0
            item.external_attr = 0x20
            z.writestr(item, path.read_bytes(), compress_type=zipfile.ZIP_DEFLATED)
    with zipfile.ZipFile(xap) as z:
        if z.testzip() or len(z.namelist()) != len(files):
            raise RuntimeError("Invalid XAP archive")
        sl = ET.fromstring(z.read("AppManifest.xaml"))
        wm = ET.fromstring(z.read("WMAppManifest.xml"))
        for part in sl.findall(".//{*}AssemblyPart"):
            if z.read(part.get("Source"))[:2] != b"MZ":
                raise RuntimeError("Invalid assembly")
        for tag in ("IconPath", "SmallImageURI", "BackgroundImageURI"):
            path = wm.find(".//" + tag).text.replace(chr(92), "/")
            if z.read(path)[:4] != b"\x89PNG":
                raise RuntimeError("Invalid tile asset")
        agent = wm.find(".//BackgroundServiceAgent")
        if (agent.get("Source") + ".dll" not in files or
                agent.get("Type") != "MinuteAgent.ScheduledAgent" or
                sl.get("EntryPointType") != "MinuteProbe.App"):
            raise RuntimeError("Manifest entry point mismatch")
    print("Built", xap, "\nSHA256", digest(xap))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--cab", help="Use an offline copy of the English SDK 8.0 core CAB")
    args = p.parse_args()
    WORK.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    compile_sources(references(args.cab))
    package()
