"""Check a Pocket Bridge 0.2 deployment and export its existing public CA for WP8.1.

Run on the trusted setup PC with: py -3 LumiaTrust.py
Use --ready PATH if you prepared the phone apps in a different output folder.
No administration rights or extra Python packages are needed. No certificate is
installed automatically. The only network request is an unauthenticated GET /health
to the specific public IPv4 address and port in the local profile, over verified TLS.
"""

import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import re
import ssl
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load_profile(ready):
    text = (ready / "relay.txt").read_text(encoding="ascii").splitlines()
    require(
        len(text) == 4 and text[0] == "PB1", "Expected a Pocket Bridge 0.2 relay.txt."
    )
    _, host, number, encoded = text
    ip = ipaddress.IPv4Address(host)
    port = int(number)
    require(
        ip.is_global and not ip.is_multicast and 1024 <= port <= 65535 and port != 8008,
        "Unexpected IP address or port in relay.txt.",
    )
    root = base64.b64decode(encoded, validate=True)
    pem = (ready / "ca.pem").read_text(encoding="ascii")
    require(
        pem.count("-----BEGIN CERTIFICATE-----") == 1
        and ssl.PEM_cert_to_DER_cert(pem) == root,
        "ca.pem and relay.txt use different roots.",
    )
    digest = hashlib.sha256(root).hexdigest().upper()
    details = ready / "details.txt"
    if details.exists():
        lines = details.read_text(encoding="ascii").splitlines()
        require(
            "Root SHA-256 " + digest in lines
            and f"Endpoint https://{ip}:{port}/health" in lines,
            "details.txt belongs to another preparation run.",
        )
    with zipfile.ZipFile(ready / "PocketInbox.appx") as app:
        for name in ("RelayRoot.cer", "AppxManifest.xml", "endpoint.js"):
            require(
                app.namelist().count(name) == 1
                and app.getinfo(name).file_size <= 32768,
                f"Missing, duplicated or unexpected {name} in PocketInbox.appx.",
            )
        require(
            app.read("RelayRoot.cer") == root,
            "The APPX uses a different root. Find the ready folder used to configure the server.",
        )
        manifest = ElementTree.fromstring(app.read("AppxManifest.xml"))
        node = manifest.find(
            "./{*}Extensions/{*}Extension[@Category='windows.certificates']"
            "/{*}Certificates/{*}Certificate[@StoreName='Root']"
        )
        require(
            node is not None and node.get("Content") == "RelayRoot.cer",
            "This APPX does not declare the expected root certificate.",
        )
        match = re.fullmatch(
            r"this\.RelayEndpoint\s*=\s*(\{[^;]+\});\s*",
            app.read("endpoint.js").decode("ascii"),
        )
        require(
            match and json.loads(match[1]) == {"ip": host, "port": port},
            "The APPX and Android file target different addresses.",
        )
    return host, port, root, digest


def verify_live(ready, host, port, root):
    # No OS fallback trust, redirects, proxy, user credentials or phone tokens.
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_verify_locations(cadata=root)
    anchors = ctx.get_ca_certs(binary_form=True)
    require(root in anchors, "The supplied certificate is not a CA.")
    leaf = ready / "upload" / "tls.crt"
    # Some managed Python distributions preload additional trusted roots.
    # In that case require an exact match to the original server leaf too.
    require(
        len(anchors) == 1 or leaf.exists(),
        "Find the original ready/upload/tls.crt for the additional identity check.",
    )
    conn = http.client.HTTPSConnection(host, port, timeout=10, context=ctx)
    try:
        conn.connect()
        live = conn.sock.getpeercert(binary_form=True)
        cert = conn.sock.getpeercert()
        require(
            ("IP Address", host) in cert.get("subjectAltName", ()),
            "No matching IP address in the server certificate.",
        )
        require(live != root, "Unexpected root certificate used as server certificate.")
        if leaf.exists():
            require(
                ssl.PEM_cert_to_DER_cert(leaf.read_text(encoding="ascii")) == live,
                "The live certificate differs from the one in upload/tls.crt.",
            )
        conn.request("GET", "/health", headers={"Connection": "close"})
        reply = conn.getresponse()
        require(
            reply.status == 200 and json.loads(reply.read(4096)) == {"ok": True},
            "The HTTPS endpoint did not return the Pocket Bridge health response.",
        )
        return cert["notAfter"]
    finally:
        conn.close()


def export(ready):
    host, port, root, digest = load_profile(ready)
    print(f"Local APPX, relay.txt and ca.pem match. Checking {host}:{port} ...")
    expiry = verify_live(ready, host, port, root)
    path = ready / ("PocketBridgeRoot-" + digest[:12] + ".cer")
    if path.is_symlink():
        raise ValueError("Refusing to write through a link.")
    if not path.exists():
        with path.open("xb") as f:
            f.write(root)
    require(path.read_bytes() == root, "Existing output differs. No files replaced.")
    print("PASS. TLS 1.2, IP address, private CA and relay health verified.")
    print("Server certificate expires:", expiry)
    print("Public CA SHA-256:", digest)
    print("Public certificate:", path.resolve())
    print("No keys or tokens were copied. Nothing was installed.")
    print("Compare the digest with your original details.txt before trusting this CA.")
    print("Manual installation on a phone makes this root available to other apps.")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ready", type=Path, help="The existing output folder from prepare.py"
    )
    args = parser.parse_args()
    ready = args.ready if args.ready else Path("ready")
    if not args.ready and not ready.is_dir():
        ready = Path(__file__).resolve().parent / "ready"
    if not ready.is_dir():
        parser.error(
            "Run from the original PocketBridge-0.2 folder, or use --ready PATH."
        )
    try:
        export(ready)
    except ssl.SSLCertVerificationError as error:
        print(
            "STOP. The live certificate could not be verified with this root:",
            error.verify_message,
            file=sys.stderr,
        )
        print(
            "Check which ready folder was uploaded, the server certificate and the clock.",
            file=sys.stderr,
        )
        return 1
    except (
        OSError,
        ValueError,
        KeyError,
        http.client.HTTPException,
        zipfile.BadZipFile,
        ElementTree.ParseError,
    ) as error:
        print("STOP. Do not install a certificate:", error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
