"""Provision one IP-only relay on your trusted PC. No network or CA account required."""

import argparse
import base64
import datetime as dt
import hashlib
import ipaddress
import os
import re
import shutil
import tempfile
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from wp.build import package

ROOT = Path(__file__).resolve().parent
PEM = serialization.Encoding.PEM


def identity(ip):
    """Issue one TLS leaf. The root key only exists in memory, never on disk."""
    now = dt.datetime.now(dt.UTC).replace(microsecond=0)
    expiry = now + dt.timedelta(days=365)
    root_key = rsa.generate_private_key(65537, 3072)
    tls_key = rsa.generate_private_key(65537, 2048)
    cn = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "Pocket Bridge " + str(ip))]
    )
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, str(ip))])

    def builder(name, key, end):
        return (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(cn)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(days=1))
            .not_valid_after(end)
            .add_extension(
                x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False
            )
            .add_extension(
                x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    root_key.public_key()
                ),
                False,
            )
        )

    ca = (
        builder(cn, root_key, expiry + dt.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
        .add_extension(
            x509.KeyUsage(False, False, False, False, False, True, True, False, False),
            True,
        )
        .sign(root_key, hashes.SHA256())
    )
    cert = (
        builder(subject, tls_key, expiry)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
        .add_extension(
            x509.KeyUsage(True, False, True, False, False, False, False, False, False),
            True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), False)
        .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip)]), False)
        .sign(root_key, hashes.SHA256())
    )
    return ca, cert, tls_key, expiry


def save_private(path, data):
    with os.fdopen(
        os.open(
            path,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
            0o600,
        ),
        "wb",
    ) as out:
        out.write(data)


def build(ip, port, env, target):
    ip = ipaddress.IPv4Address(ip)
    if not ip.is_global or ip.is_multicast:
        raise ValueError("Use the public IPv4 address, without https:// or :port.")
    if not 1024 <= port <= 65535 or port == 8008:
        raise ValueError(
            "Use a port from 1024 through 65535, excluding the private backend 8008."
        )
    if target.exists():
        raise ValueError(
            f"{target} already exists. Reuse it or specify a new --out folder."
        )
    # Refuse to silently mix credentials from a different pairing or a different address.
    raw = env.read_bytes().replace(b"\r\n", b"\n").decode("ascii")
    match = re.fullmatch(
        r"RELAY_IP=([0-9.]+)\nSEND_SHA=([0-9a-f]{64})\nREAD_SHA=([0-9a-f]{64})\n?", raw
    )
    if not match or match[1] != str(ip) or match[2] == match[3]:
        raise ValueError(
            "The relay.env file is invalid or belongs to another IP. Keep the original file."
        )
    ca, cert, key, expiry = identity(ip)
    der = ca.public_bytes(serialization.Encoding.DER)
    digest = hashlib.sha256(der).hexdigest().upper()
    with tempfile.TemporaryDirectory(dir=target.parent) as work:
        out = Path(work) / "ready"
        out.mkdir(mode=0o700)
        server = out / "upload"
        server.mkdir(mode=0o700)
        for name in [
            "install.sh",
            "relay.py",
            "private.nginx",
            "pocketbridge.service",
            "pocketbridge-https.service",
            "pocketbridge-prune.service",
            "pocketbridge-prune.timer",
        ]:
            shutil.copyfile(ROOT / "server" / name, server / name)
        save_private(server / "relay.env", raw.encode("ascii"))
        save_private(
            server / "tls.key",
            key.private_bytes(
                PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
            ),
        )
        (server / "tls.crt").write_bytes(cert.public_bytes(PEM))
        (server / "port").write_bytes(f"{port}\n".encode("ascii"))
        (server / "ca.pem").write_bytes(ca.public_bytes(PEM))
        (out / "ca.pem").write_bytes(ca.public_bytes(PEM))
        # Only a public certificate and address are carried to the apps.
        (out / "relay.txt").write_bytes(
            f"PB1\n{ip}\n{port}\n".encode("ascii") + base64.b64encode(der) + b"\n"
        )
        package(out / "PocketInbox.appx", (str(ip), port), der)
        shutil.copyfile(ROOT / "apps" / "PocketBridge.apk", out / "PocketBridge.apk")
        (out / "details.txt").write_text(
            f"Endpoint https://{ip}:{port}/health\nRoot SHA-256 {digest}\nTLS expires {expiry.isoformat()}\n"
            "Copy only upload/ to the VPS. Its tls.key is private. Keep both phone codes off the VPS.\n",
            encoding="ascii",
        )
        out.rename(target)
    return digest, expiry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ip", help="public IPv4 address")
    parser.add_argument(
        "--port", default=8443, type=int, help="public HTTPS port (default 8443)"
    )
    parser.add_argument("--env", type=Path, default=Path("relay.env"))
    parser.add_argument("--out", type=Path, default=Path("ready"))
    args = parser.parse_args()
    if not args.env.is_file():
        parser.error(
            "Missing relay.env. Copy your existing one here. For a NEW pair only, run python pair.py YOUR_IP first."
        )
    try:
        digest, expiry = build(args.ip, args.port, args.env, args.out)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"Prepared {args.out} for https://{args.ip}:{args.port}/health")
    print(f"Match this Android root SHA-256 before saving: {digest}")
    print(f"Replace the TLS certificate before {expiry.date()} UTC. See README.md.")
    print("Upload only the upload subfolder. Keep its private tls.key confidential.")


if __name__ == "__main__":
    main()
