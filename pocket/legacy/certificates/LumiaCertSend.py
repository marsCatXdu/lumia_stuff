"""Send just the verified Pocket Bridge root to a Windows Phone browser.
Run on the trusted setup PC: py -3 LumiaCertSend.py
Use a private network you control. Stop with Ctrl+C. No firewall changes.
"""

import argparse
import base64
import hashlib
import http.server
import ipaddress
import secrets
import socket
import ssl
import sys
import time
from pathlib import Path

LAN = tuple(
    ipaddress.IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
)
TTL = 180


def lan(address):
    return any(ipaddress.IPv4Address(address) in net for net in LAN)


def read_cert(ready):
    lines = (ready / "relay.txt").read_text(encoding="ascii").splitlines()
    if len(lines) != 4 or lines[0] != "PB1":
        raise ValueError(
            "Unexpected relay.txt. Use the existing Pocket Bridge 0.2 ready folder."
        )
    host = str(ipaddress.IPv4Address(lines[1]))
    der = base64.b64decode(lines[3], validate=True)
    digest = hashlib.sha256(der).hexdigest().upper()
    name = "PocketBridgeRoot-" + digest[:12] + ".cer"
    path = ready / name
    if not path.is_file() or path.is_symlink():
        raise ValueError(f"Expected {name} in {ready}. Run LumiaTrust.py there first.")
    if path.read_bytes() != der:
        raise ValueError("The exported .cer does not match relay.txt.")
    if ssl.PEM_cert_to_DER_cert((ready / "ca.pem").read_text(encoding="ascii")) != der:
        raise ValueError("The exported .cer does not match ca.pem.")
    if (
        "Root SHA-256 " + digest
        not in (ready / "details.txt").read_text(encoding="ascii").splitlines()
    ):
        raise ValueError("Root fingerprint differs from details.txt.")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_verify_locations(cadata=der)
    if der not in context.get_ca_certs(binary_form=True):
        raise ValueError("This file is not a root certificate.")
    return host, der, digest


def choose_ip(manual):
    if manual:
        if not lan(manual):
            raise ValueError(
                "Use the private IPv4 address of your PC's Wi-Fi or hotspot adapter."
            )
        return str(ipaddress.IPv4Address(manual))
    ips = sorted(
        {
            c[4][0]
            for c in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
            if lan(c[4][0])
        }
    )
    if not ips:
        raise ValueError(
            "No private address found. Run ipconfig, then use --ip followed by your PC's Wi-Fi IPv4 address."
        )
    if len(ips) == 1:
        return ips[0]
    print("Choose your PC's Wi-Fi or hotspot IPv4 address. Check ipconfig if unsure.")
    for n, ip in enumerate(ips, 1):
        print(f"  {n}. {ip}")
    idx = input("Number: ").strip()
    if not idx.isdecimal() or not 1 <= int(idx) <= len(ips):
        raise ValueError("No address selected.")
    return ips[int(idx) - 1]


class LocalServer(http.server.HTTPServer):
    # Never map URLs to files. The response is one immutable, prechecked byte string.
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        socket.socket.bind(self.socket, self.server_address)
        self.server_address = self.socket.getsockname()
        self.server_name, self.server_port = self.server_address

    def verify_request(self, request, client_address):
        request.settimeout(3)
        return lan(client_address[0])

    def handle_error(self, request, client_address):
        pass


class SendCert(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_cert(self, body):
        srv = self.server
        if (
            self.path != srv.route
            or self.headers.get("Host", "") != f"{srv.server_name}:{srv.server_port}"
            or time.monotonic() >= srv.deadline
        ):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/x-x509-ca-cert")
        self.send_header(
            "Content-Disposition", 'inline; filename="PocketBridgeRoot.cer"'
        )
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(srv.cert)))
        self.send_header("Connection", "close")
        self.end_headers()
        if body:
            self.wfile.write(srv.cert)
            srv.count += 1
            print(
                "Certificate sent. Check the install prompt on the phone.", flush=True
            )

    def do_GET(self):
        self.send_cert(True)

    def do_HEAD(self):
        self.send_cert(False)


def make_server(address, port, der):
    if not lan(address):
        raise ValueError("Select a private adapter.")
    server = LocalServer((address, port), SendCert)
    server.timeout = 0.4
    server.route = "/" + str(100000 + secrets.randbelow(900000)) + ".cer"
    server.cert = der
    server.count = 0
    server.deadline = time.monotonic() + TTL
    return server


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ready", type=Path, default=None)
    parser.add_argument("--ip", help="PC's private LAN address, not the VPS address")
    parser.add_argument(
        "--port", default=8787, type=int, help="temporary PC port (default 8787)"
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Use an unprivileged PC port from 1024 through 65535.")
    ready = args.ready if args.ready else Path("ready")
    if not args.ready and not ready.is_dir():
        ready = Path(__file__).resolve().parent / "ready"
    try:
        host, der, digest = read_cert(ready)
        address = choose_ip(args.ip)
        with make_server(address, args.port, der) as server:
            print(
                "Use only your own trusted Wi-Fi or hotspot. No shared/public networks."
            )
            print("If Windows asks, allow Python on private networks only.")
            print(
                "On the Lumia, type this complete HTTP address into Internet Explorer:"
            )
            print(f"\n  http://{address}:{server.server_port}{server.route}\n")
            print("Expected issuer: Pocket Bridge " + host)
            print("SHA-256:         " + digest)
            print(
                "SHA-1 thumbprint: "
                + hashlib.sha1(der, usedforsecurity=False).hexdigest().upper()
            )
            print(
                "Verify the certificate on the phone before accepting it. Installation affects all apps."
            )
            print(
                "Sharing only the public .cer for up to 3 minutes. Press Ctrl+C to stop.",
                flush=True,
            )
            while time.monotonic() < server.deadline and server.count < 4:
                server.handle_request()
            print("Sharing stopped.")
    except KeyboardInterrupt:
        print("\nSharing stopped.")
    except (OSError, ValueError, EOFError) as exc:
        print("Stopped:", exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
