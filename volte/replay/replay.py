"""Reproduce the offline Windows Phone QMI tests. No Windows or radio is started."""

import argparse
import csv
import hashlib
import json
import re
import struct
from pathlib import Path

import pefile
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_MODE_THUMB,
    UC_PROT_EXEC,
    UC_PROT_READ,
    UC_PROT_WRITE,
    Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_R1,
    UC_ARM_REG_R2,
    UC_ARM_REG_R3,
    UC_ARM_REG_SP,
)


def scan_bytes(b):
    """Locate plausible 32-bit Qualcomm service descriptors in a Windows PE file."""
    p = pefile.PE(data=b, fast_load=True)

    def offset(va):
        x = va - p.OPTIONAL_HEADER.ImageBase
        if x < 0 or x >= p.OPTIONAL_HEADER.SizeOfImage:
            raise ValueError()
        return p.get_offset_from_rva(x)

    objs = []
    for it in re.finditer(
        rb"(?=([\x01-\x0b]\0\0\0[\x00-\x09]\0\0\0..\0\0))", b, re.DOTALL
    ):
        off = it.start()
        if off % 4:
            continue
        try:
            v, maj, sid, maxlen, *data = struct.unpack_from("<4I3H2x6I", b, off)
            nums = data[:3]
            ptrs = data[3:6]
            tp, minor, _parent = data[6:]
            if not 0 < maxlen <= 0xFFFF or max(nums) > 1024 or not any(nums):
                continue
            od = offset(tp)
            nt, nmsg = struct.unpack_from("<HH", b, od)
            if nt > 1024 or nmsg > 2048:
                continue
            tables = []
            for size, va in zip(nums, ptrs):
                if not size:
                    tables.append([])
                    continue
                o = offset(va)
                tt = [struct.unpack_from("<HHH", b, o + 6 * i) for i in range(size)]
                if any(t[2] > maxlen for t in tt) or sorted({t[0] for t in tt}) != [
                    t[0] for t in tt
                ]:
                    raise ValueError()
                tables.append(tt)
            objs.append(
                {
                    "offset": hex(off),
                    "service": hex(sid),
                    "library": v,
                    "major": maj,
                    "minor": minor if v >= 5 else None,
                    "maxlen": maxlen,
                    "nmsg": nmsg,
                    "counts": nums,
                    "reqs": tables[0],
                    "resps": tables[1],
                    "inds": tables[2],
                }
            )
        except (ValueError, struct.error, pefile.PEFormatError):
            pass
    return objs


def static_size(buf, base, off, msg):
    """Read a C structure size via the 4-bit table number and 12-bit message index."""
    u32 = lambda i: struct.unpack_from("<I", buf, i)[0]
    rva = lambda i: u32(i) - base
    typ = rva(off + 36)
    refs = rva(typ + 16)
    sub = rva(refs + (msg >> 12) * 4)
    assert (msg & 4095) < struct.unpack_from("<H", buf, sub + 2)[0]
    return u32(rva(sub + 12) + (msg & 4095) * 8)


def initialize(client, table, entry_name=b"qmi_idl_get_message_c_struct_len"):
    c = pefile.PE(str(client), fast_load=True)
    t = pefile.PE(str(table), fast_load=True)
    c.parse_data_directories(directories=[0, 1])
    t.parse_data_directories(directories=[5])
    # Both modules prefer the same base. Only the client executes.
    base = 0x30000000
    cb = c.OPTIONAL_HEADER.ImageBase
    f = (
        cb
        + next(
            i.address for i in c.DIRECTORY_ENTRY_EXPORT.symbols if i.name == entry_name
        )
    ) | 1
    u = Uc(UC_ARCH_ARM, UC_MODE_THUMB)
    buf = t.get_memory_mapped_image(ImageBase=base)
    for start, data, prot in [
        (cb, c.get_memory_mapped_image(), UC_PROT_READ | UC_PROT_EXEC),
        (base, buf, UC_PROT_READ),
    ]:
        u.mem_map(start, (len(data) + 4095) & ~4095, prot)
        u.mem_write(start, data)
    u.mem_map(0x60000000, 0x10000, UC_PROT_READ | UC_PROT_WRITE)
    # Model the C runtime calls used by the two exported functions.
    shim = 0x50000000
    u.mem_map(shim, 4096, UC_PROT_READ | UC_PROT_EXEC)
    entry = {}
    jmp = {}
    for dll in c.DIRECTORY_ENTRY_IMPORT:
        for sym in dll.imports:
            if sym.name in (
                b"setjmp",
                b"longjmp",
                b"memset",
                b"memcpy",
                b"memcpy_s",
                b"strlen",
            ):
                va = shim + len(entry) * 4
                entry[va] = sym.name
                u.mem_write(va, bytes.fromhex("7047"))
                u.mem_write(sym.address, struct.pack("<I", va | 1))

    def runtime(emu, pc, sz, userdata):
        op = entry[pc]
        arg0, arg1, arg2 = [
            emu.reg_read(z) for z in (UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_R2)
        ]
        if op == b"memset":
            assert 0x60000000 <= arg0 <= arg0 + arg2 <= 0x60010000
            emu.mem_write(arg0, bytes([arg1 & 255]) * arg2)
        elif op in (b"memcpy", b"memcpy_s"):
            source, length = (
                (arg1, arg2) if op == b"memcpy" else (arg2, emu.reg_read(UC_ARM_REG_R3))
            )
            assert (
                op == b"memcpy" or length <= arg1
            ) and 0x60000000 <= arg0 <= arg0 + length <= 0x60010000
            emu.mem_write(arg0, bytes(emu.mem_read(source, length)))
            if op == b"memcpy_s":
                emu.reg_write(UC_ARM_REG_R0, 0)
        elif op == b"strlen":
            # Synthetic request/response strings in the test data region.
            assert 0x60000000 <= arg0 < 0x60010000
            length = bytes(emu.mem_read(arg0, min(512, 0x60010000 - arg0))).index(0)
            emu.reg_write(UC_ARM_REG_R0, length)
        elif op == b"setjmp":
            jmp[arg0] = emu.context_save()
            emu.reg_write(UC_ARM_REG_R0, 0)
        elif op == b"longjmp":
            emu.context_restore(jmp[arg0])
            emu.reg_write(UC_ARM_REG_R0, arg1 or 1)
            emu.reg_write(UC_ARM_REG_PC, emu.reg_read(UC_ARM_REG_LR))

    u.hook_add(UC_HOOK_CODE, runtime, begin=shim, end=shim + 255)
    return t, base, f, u, buf


def run(client, table, service):
    t, base, f, u, buf = initialize(client, table)
    off = t.get_rva_from_offset(int(service["offset"], 16))
    ptr = base + off
    sp = 0x60008000
    out = sp + 256
    stop = 0x60000000
    registers = [
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_R3,
        UC_ARM_REG_SP,
        UC_ARM_REG_LR,
    ]
    data = []
    for kind, key in enumerate(("reqs", "resps", "inds")):
        for msg, index, maxwire in service[key]:
            expected = static_size(buf, base, off, index)
            for reg, val in zip(registers, [ptr, kind, msg, out, sp, stop | 1]):
                u.reg_write(reg, val)
            u.mem_write(out, b"\xff" * 4)
            try:
                u.emu_start(f, stop, count=20000)
            except Exception as e:
                print("Emulation stopped", e, hex(u.reg_read(UC_ARM_REG_PC)))
                raise
            assert u.reg_read(UC_ARM_REG_PC) == stop
            result = struct.unpack(
                "<i", u.reg_read(UC_ARM_REG_R0).to_bytes(4, "little")
            )[0]
            output = int.from_bytes(u.mem_read(out, 4), "little")
            data.append(
                {
                    "client": client.name,
                    "table": table.name,
                    "service": service["service"],
                    "direction": key,
                    "msg": hex(msg),
                    "expected": expected,
                    "rc": result,
                    "output": output if output != 0xFFFFFFFF else None,
                    "match": (result == 0 and output == expected),
                }
            )
    return data


def run_encode(c, tpath, service, ids):
    t, base, f, u, buf = initialize(c, tpath, b"qmi_idl_message_encode")
    off = t.get_rva_from_offset(int(service["offset"], 16))
    # The request contains two one-byte fields for SIP configuration.
    sp = 0x60008000
    out = sp + 256
    src = sp + 1024
    dst = sp + 2048
    stop = 0x60000000
    registers = [
        UC_ARM_REG_R0,
        UC_ARM_REG_R1,
        UC_ARM_REG_R2,
        UC_ARM_REG_R3,
        UC_ARM_REG_SP,
        UC_ARM_REG_LR,
    ]
    rows = []
    for mid, index, maxwire in service["reqs"]:
        if mid not in ids:
            continue
        size = static_size(buf, base, off, index)
        assert mid == 0x2A and size in (14, 32)
        for reg, val in zip(registers, [base + off, 0, mid, src, sp, stop | 1]):
            u.reg_write(reg, val)
        u.mem_write(sp, struct.pack("<4I", size, dst, 512, out))
        u.mem_write(out, b"\xff" * 4)
        u.mem_write(src, b"\x01\x01" + bytes(size - 2))
        u.emu_start(f, stop, count=20000)
        assert u.reg_read(UC_ARM_REG_PC) == stop
        result = struct.unpack("<i", u.reg_read(UC_ARM_REG_R0).to_bytes(4, "little"))[0]
        output = int.from_bytes(u.mem_read(out, 4), "little")
        rows.append(
            {
                "client": c.name,
                "table": tpath.name,
                "service": service["service"],
                "direction": "reqs",
                "msg": hex(mid),
                "wire": bytes(u.mem_read(dst, 4)).hex()
                if result == 0 and output == 4
                else "",
                "expected": 4,
                "rc": result,
                "output": output if output != 0xFFFFFFFF else None,
                "match": (
                    result == 0
                    and output == 4
                    and bytes(u.mem_read(dst, 4)) == bytes.fromhex("10010001")
                ),
            }
        )
    return rows


def main():
    if not __debug__:
        raise SystemExit("Use Python without -O")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument(
        "inputs", type=Path, help="Folder containing 925sg/, 1520gb/ and Mi4/"
    )
    cli.add_argument("results", type=Path, help="New output directory")
    args = cli.parse_args()
    hashes = json.loads(Path(__file__).with_name("inputs.json").read_text())
    for name, entry in hashes.items():
        if entry.get("probe_only"):
            continue
        if (
            hashlib.sha256((args.inputs / name).read_bytes()).hexdigest()
            != entry["sha256"]
        ):
            raise SystemExit(f"Unexpected input, stopping before emulation: {name}")
    clients = [
        args.inputs / "925sg/qccium8960.dll",
        args.inputs / "1520gb/qccium8974.dll",
    ]
    cases = [
        ("925sg", "WMRil.dll", "0x12", 37),
        ("1520gb", "WMRil.dll", "0x12", 92),
        ("1520gb", "WMRil.dll", "0x21", 14),
        ("Mi4", "qcImsQMIDaemon8974.dll", "0x12", 94),
    ]
    length_rows = []
    encode_rows = []
    for name, dll, sid, n in cases:
        p = args.inputs / name / dll
        (svc,) = [s for s in scan_bytes(p.read_bytes()) if s["service"] == sid]
        for client in clients:
            expected_rc = -48 if (client == clients[0] and name != "925sg") else 0
            rows = run(client, p, svc)
            assert len(rows) == n
            for row in rows:
                row.update(source=name)
                assert row["rc"] == expected_rc and (expected_rc or row["match"])
            length_rows += rows
            print(
                name,
                dll,
                sid,
                client.name,
                "metadata",
                sum(row["match"] for row in rows),
                "/",
                n,
                "return",
                expected_rc,
            )
            if sid == "0x12":
                (row,) = run_encode(client, p, svc, [0x2A])
                row.update(source=name)
                assert row["rc"] == expected_rc and (expected_rc or row["match"])
                encode_rows.append(row)
                print(
                    "  encoded 0x2a", row["wire"] or "no payload", "return", row["rc"]
                )
    args.results.mkdir(exist_ok=False, parents=True)
    for file, rows in [("lengths.csv", length_rows), ("encode.csv", encode_rows)]:
        with (args.results / file).open("w", newline="") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=list(rows[0]), lineterminator="\n"
            )
            writer.writeheader()
            writer.writerows(rows)
    print("Verified all metadata and encoding results.")


if __name__ == "__main__":
    main()
