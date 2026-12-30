"""Recreate the firmware survey from the recorded factory releases and Mi 4 files."""

import argparse
import csv
import gzip
import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import libarchive
import pefile
from ffu import MainOS
from Registry import Registry
from replay.prepare import read_part
from replay.replay import scan_bytes

HERE = Path(__file__).resolve().parent
REFERENCE = HERE / "results"


def records(name):
    with (REFERENCE / name).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def xml_text(data):
    if data.startswith(b"\x1f\x8b"):
        data = gzip.decompress(data)
    return data.decode(
        "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
    )


def pe_info(data):
    image = pefile.PE(data=data, fast_load=True)
    image.parse_data_directories(directories=[0, 1, 2, 13])
    imports = {}
    for key in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
        for dep in getattr(image, key, []):
            imports[dep.dll.decode().lower()] = [
                imp.name.decode() if imp.name else f"#{imp.ordinal}"
                for imp in dep.imports
            ]
    exports = {
        sym.name.decode()
        for sym in getattr(
            getattr(image, "DIRECTORY_ENTRY_EXPORT", None), "symbols", []
        )
        if sym.name
    }
    version = ""
    if getattr(image, "VS_FIXEDFILEINFO", None):
        fixed = image.VS_FIXEDFILEINFO[0]
        major, minor = fixed.FileVersionMS, fixed.FileVersionLS
        version = f"{major >> 16}.{major & 65535}.{minor >> 16}.{minor & 65535}"
    return version, imports, exports


def service_rows(code, dll, objects):
    for obj in objects:
        yield dict(
            sample=code,
            dll=dll,
            file_offset=obj["offset"],
            service=obj["service"],
            idl_library_version=obj["library"],
            idl_major=obj["major"],
            idl_minor=obj["minor"],
            requests=obj["counts"][0],
            responses=obj["counts"][1],
            indications=obj["counts"][2],
            **{
                key + "_ids": " ".join(f"0x{entry[0]:04x}" for entry in obj[key])
                for key in ("reqs", "resps", "inds")
            },
        )


def apns(node, suffix):
    return [
        elem.get("value", "").strip().lower()
        if suffix.startswith("gprs")
        else elem.get("value", "").strip()
        for elem in node.iter("parm")
        if elem.get("name", "").lower().endswith(suffix)
    ]


def profile(code, mnc, label, entry, values):
    return {
        "sample": code,
        "network": "525-" + mnc.zfill(2),
        "name": label,
        "entry": entry,
        "has_ims_apn": "ims" in values,
        "apns": " ".join(dict.fromkeys(values)),
    }


def carrier_data(code, files):
    profiles = []
    legacy = []
    for name, content in files.items():
        if not name.startswith("nwp_adc_db_"):
            continue
        root = ET.fromstring(xml_text(content))
        legacy.extend(apns(root, "gprsinfoaccesspointname"))
        if code not in ("920sg", "925sg", "1020sg"):
            continue
        for op in root.findall("operator"):
            mnc = op.findtext("mnc")
            label = op.findtext("name", "")
            if (
                op.findtext("mcc") == "525"
                and mnc in ("1", "3", "5")
                and "postpaid" in label.lower()
            ):
                profiles.append(
                    profile(code, mnc, label, name, apns(op, "gprsinfoaccesspointname"))
                )
    if "uicc_connectivity.xml" in files:
        # The CAB entry numbers differ by build. Resolve them through the matching XML.
        wanted = {}
        for line in xml_text(files["uicc_connectivity.xml"]).splitlines():
            if 'mcc="525"' not in line or 'SettingsGroup="Connections"' not in line:
                continue
            node = ET.fromstring(line.strip())
            mnc, label = node.get("mnc"), node.get("uiname", "")
            if mnc in ("01", "03", "05") and "postpaid" in label.lower():
                wanted[node.get("Data").split("\\")[-1]] = (mnc, label)
        found = {}
        with libarchive.memory_reader(
            files["provisiondatacriticalsettings.cab"]
        ) as cab:
            for item in cab:
                if item.pathname in wanted:
                    root = ET.fromstring(xml_text(b"".join(item.get_blocks())))
                    found[item.pathname] = apns(root, "accesspointname")
        for key, (mnc, label) in wanted.items():
            profiles.append(profile(code, mnc, label, key, found[key]))
    return legacy.count("ims") if legacy else "n/a", profiles


def inspect(row, image, files):
    code = row["sample"]
    manifest = xml_text(files["microsoft.mainos.production.dsm.xml"])
    version = ".".join(
        re.search(
            r'<Version Major="(\d+)" Minor="(\d+)" QFE="(\d+)" Build="(\d+)"', manifest
        ).groups()
    )
    if version.split(".")[2] != re.search(
        r"<parent-branch-build>(\d+)", xml_text(files["buildinfo.xml"])
    ).group(1):
        raise ValueError(f"Inconsistent build metadata in {code}")
    reg = Registry.Registry(io.BytesIO(files["system"]))
    name = (
        reg.open(r"ControlSet001\Services\RILAdaptation\Parameters\0000")
        .value("RILPath")
        .value()
    )
    services = [
        k.name()
        for k in reg.open(r"ControlSet001\Services").subkeys()
        if re.match("^(IMS|RTP)", k.name(), re.IGNORECASE)
    ]
    ril = files[name.lower()]
    chip = re.search(r"MSM(8960|8974)", image.platform)[1]
    opts = scan_bytes(ril)
    tables = {o["service"]: o for o in opts}
    settings = tables["0x12"]
    support = sorted(
        Path(path).name
        for path in image.files
        if re.search(
            r"/(qcdiaglogging\d*|qcsium\d*|qcims(?:data|qmi)daemon\d*|qcimsrtpsvc\d*)\.dll$",
            path,
            re.IGNORECASE,
        )
    )
    count, profiles = carrier_data(code, files)
    result = {
        "sample": code,
        "variant": row["variant"],
        "model": row["model"],
        "product_code": row["product_code"],
        "firmware": row["firmware"],
        "mainos": version,
        "platform": image.platform,
        "RIL": name,
        "ril_file_version": pe_info(ril)[0],
        "ril_sha256": digest(ril),
        "client_sha256": digest(files[f"qccium{chip}.dll"]),
        "mbb_sha256": digest(files[f"qcmbb{chip}.sys"]),
        "modem_sw_sha256": digest(files[f"qcdsp2{chip}.mbn"]),
        "ims_settings_idl": settings["library"],
        "ims_settings_req": len(settings["reqs"]),
        "imsa_table": "found" if "0x21" in tables else "undetected",
        "IMS_RTP_service_names": ",".join(services),
        "qc_support_files": ",".join(support),
        "legacy_adc_ims_apn_count": count,
        "verified_blocks": image.verified_blocks,
        "ffu_bytes": image.size,
        "url": row["url"],
    }
    return result, service_rows(code, name, opts), profiles


def mi4_file(entry, args):
    name = Path(entry["path"]).name
    path = args.cache / "Mi4" / name
    if args.cached or (args.fetch and path.exists()):
        return path.read_bytes()
    pinned = json.loads((HERE / "replay/inputs.json").read_text())[
        "Mi4/qcImsQMIDaemon8974.dll"
    ]
    item = {"url": pinned["url"].rsplit("/", 1)[0] + "/" + name, "file": name}
    data = read_part(item, 0, int(entry["bytes"]), args.source)
    if args.fetch and digest(data) == entry["sha256"]:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


def verify_file(entry, data):
    result = {
        "sample": entry["sample"],
        "path": entry["path"],
        "bytes": len(data),
        "sha256": digest(data),
    }
    if result["sha256"] != entry["sha256"] or result["bytes"] != int(entry["bytes"]):
        raise ValueError(f"Unexpected bytes for {entry['sample']} {entry['path']}")
    return result


def collect(args):
    targets = records("sha256.csv")
    variants = records("images.csv")
    images = []
    hashes = []
    tables = []
    profiles = []
    dependencies = []
    exports = {}
    for row in variants:
        code = row["sample"]
        with MainOS(row, args.cache, args.source, args.fetch) as image:
            files = {}
            for entry in targets:
                if entry["sample"] != code:
                    continue
                data = image.file(entry["path"])
                hashes.append(verify_file(entry, data))
                files[Path(entry["path"]).name.lower()] = data
            # The original survey also inspected the OEM registry packages.
            for path in image.files:
                if re.search(
                    r"/Nokia\.(MovialIMS.*|Library_WMRil.+|QC8960\.mbb)\.reg$",
                    path,
                    re.IGNORECASE,
                ):
                    image.file(path)
            result, objects, carriers = inspect(row, image, files)
            images.append(result)
            tables.extend(objects)
            profiles.extend(carriers)
            if code in ("925sg", "1520gb"):
                exports[code] = {
                    k: pe_info(b)[2]
                    for k, b in files.items()
                    if k.startswith(("qccium", "qcsium", "qcdiaglogging", "cmoemutil"))
                }
            print(
                code,
                image.platform,
                image.verified_blocks,
                "verified blocks",
                flush=True,
            )
    for entry in targets:
        if entry["sample"] != "Mi4":
            continue
        name = Path(entry["path"]).name
        data = mi4_file(entry, args)
        hashes.append(verify_file(entry, data))
        tables.extend(service_rows("Mi4", name, scan_bytes(data)))
        for lib, names in pe_info(data)[1].items():
            if not lib.startswith(("qc", "cmoemutil")):
                continue
            s4 = lib.replace("8974", "8960")
            for symbol in names:
                dependencies.append(
                    {
                        "consumer": name,
                        "library": lib,
                        "symbol": symbol,
                        "stock_1520_export": symbol
                        in exports["1520gb"].get(lib, set()),
                        "s4_name_checked": s4,
                        "s4_export": symbol in exports["925sg"][s4]
                        if s4 in exports["925sg"]
                        else "library absent",
                    }
                )
    return {
        "images": images,
        "sha256": hashes,
        "services": tables,
        "dependencies": dependencies,
        "singapore": profiles,
    }


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "output", type=Path, help="New directory for five regenerated CSV files"
    )
    cli.add_argument(
        "--cache",
        type=Path,
        default=HERE / "work",
        help="Range cache for --fetch and --cached",
    )
    group = cli.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--source",
        type=Path,
        help="Directory containing the 12 FFUs and three Mi 4 DLLs",
    )
    group.add_argument(
        "--fetch",
        action="store_true",
        help="Download and cache selected firmware ranges over HTTPS",
    )
    group.add_argument(
        "--cached", action="store_true", help="Use the range cache offline"
    )
    args = cli.parse_args()
    if args.output.exists():
        cli.error("Choose a new output directory")
    output = collect(args)
    args.output.mkdir(parents=True)
    for key, rows in output.items():
        path = args.output / (key + ".csv")
        with path.open("w", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        if path.read_bytes() != (REFERENCE / path.name).read_bytes():
            raise SystemExit(f"Inspect the differences in {path}")
        print(f"{path.name}: {len(rows)} rows match")


if __name__ == "__main__":
    main()
