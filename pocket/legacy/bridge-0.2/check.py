"""Verify the prepared IP and TLS chain from the PC without sending either token."""

import argparse
import base64
import hashlib
import http.client
import ipaddress
import json
import ssl
from pathlib import Path


def check(ready):
    tag, host, port, der = (
        (ready / "relay.txt").read_text(encoding="ascii").splitlines()
    )
    ip = ipaddress.IPv4Address(host)
    if (
        tag != "PB1"
        or not ip.is_global
        or ip.is_multicast
        or not 1024 <= int(port) <= 65535
    ):
        raise ValueError("Invalid settings")
    ca = (ready / "ca.pem").read_text(encoding="ascii")
    if ssl.PEM_cert_to_DER_cert(ca) != base64.b64decode(der, validate=True):
        raise ValueError("The CA and Android settings do not match.")
    print(f"Checking https://{ip}:{port}/health")
    print(
        "Root SHA-256", hashlib.sha256(ssl.PEM_cert_to_DER_cert(ca)).hexdigest().upper()
    )
    context = ssl.create_default_context(cadata=ca)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    conn = http.client.HTTPSConnection(host, int(port), timeout=10, context=context)
    try:
        conn.request("GET", "/health")
        response = conn.getresponse()
        if response.status != 200 or json.loads(response.read(4096)) != {"ok": True}:
            raise ValueError(f"Unexpected relay response, HTTP {response.status}.")
    finally:
        conn.close()
    print("PASS. IP certificate, TLS 1.2 and relay health verified.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("ready"))
    try:
        check(parser.parse_args().out)
    except (OSError, ValueError, http.client.HTTPException) as e:
        raise SystemExit(f"Check failed: {e}")
