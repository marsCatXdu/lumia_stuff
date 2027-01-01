"""Private HTTPS test. All sockets go to 127.0.0.1. No external CA or public IP use."""

import base64
import http.client
import ipaddress
import json
import os
import shutil
import socket
import ssl
import subprocess as sp
import sys
import tempfile
import time
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import interop as it

from prepare import build, identity, serialization

ROOT = Path(__file__).resolve().parents[1]
IP = "8.8.8.8"  # Certificate subject only.


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def make(tmp, port):
    codes = it.credentials(IP)
    env = tmp / "relay.env"
    env.write_text(codes[0], encoding="ascii")
    ready = tmp / "ready"
    digest, _ = build(IP, port, env, ready)
    assert (ready / "upload/relay.env").read_text() == codes[0]
    assert not any(p.suffix == ".key" for p in ready.glob("*"))
    app = ready / "PocketInbox.appx"
    it.get_package(tmp, app)
    with zipfile.ZipFile(app) as z:
        tree = ET.fromstring(z.read("AppxManifest.xml"))
        root = tree.find("./{*}Extensions/{*}Extension/{*}Certificates/{*}Certificate")
        assert root.get("StoreName") == "Root"
        assert z.read(root.get("Content")) == base64.b64decode(
            (ready / "relay.txt").read_text().splitlines()[3]
        )
        assert tree.find(".//{*}TrustFlags").get("ExclusiveTrust") == "true"
        assert not any(n.endswith((".key", ".env")) for n in z.namelist())
    wrong = identity(ipaddress.IPv4Address(IP))[0].public_bytes(
        serialization.Encoding.DER
    )
    (tmp / "other.txt").write_bytes(
        f"PB1\n{IP}\n{port}\n".encode() + base64.b64encode(wrong)
    )
    return codes, digest


def exercise(tmp, port, codes, digest):
    ready = tmp / "ready"
    sp.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-d",
            str(tmp),
            str(ROOT / "android/src/org/pocketbridge/sender/RelayTarget.java"),
            str(ROOT / "tests/PrivateProbe.java"),
        ],
        check=True,
    )
    sp.run(
        [
            "java",
            "-cp",
            str(tmp),
            "org.pocketbridge.sender.PrivateProbe",
            str(ready / "relay.txt"),
            str(port),
            str(tmp / "other.txt"),
            digest,
            f"{IP}:{port}",
        ],
        check=True,
    )
    a, w, expected, boxes = it.fixtures(tmp, codes)
    ctx = ssl.create_default_context(cafile=str(ready / "ca.pem"))
    ctx.maximum_version = ssl.TLSVersion.TLSv1_2

    def exchange(suffix, code, body=None, status=200):
        # Preserve IP verification even though the only TCP destination is loopback.
        conn = http.client.HTTPSConnection(IP, port, timeout=5, context=ctx)
        conn._create_connection = lambda *a, **kw: socket.create_connection(
            ("127.0.0.1", port), 5
        )
        try:
            headers = {
                "Authorization": "Bearer " + code.split("/")[2],
                "Content-Type": "application/json",
            }
            conn.request(
                "GET" if body is None else "POST", "/v1/events" + suffix, body, headers
            )
            r = conn.getresponse()
            assert r.status == status, r.status
            return json.load(r)
        finally:
            conn.close()

    exchange("?after=0", a, status=401)
    for i, box in enumerate(boxes):
        assert exchange("", a, box.encode("ascii"), 201)["seq"] == i + 1
    assert exchange("", a, boxes[-1].encode("ascii"))["seq"] == 35
    pages = [exchange("?after=" + str(n), w) for n in (0, 32, 35)]
    test = {"code": w, "pages": pages, "port": port, "expected": expected}
    sp.run(
        ["node", str(ROOT / "tests/worker.test.js"), str(tmp)],
        text=True,
        input=json.dumps(test),
        check=True,
    )


def serve(tmp):
    port = free()
    while port == 8008:
        port = free()
    backend = free()
    while port == backend:
        backend = free()
    codes, digest = make(tmp, port)
    up = tmp / "ready/upload"
    cfg = (
        (up / "private.nginx").read_text().replace("user nginx;", "master_process off;")
    )
    cfg = cfg.replace("listen @PORT@", f"listen 127.0.0.1:{port}").replace("@IP@", IP)
    cfg = cfg.replace("/etc/nginx/pocketbridge-tls", str(up)).replace(
        "127.0.0.1:8008", f"127.0.0.1:{backend}"
    )
    cfg = cfg.replace("/run/nginx-pocketbridge.pid", "nginx.pid")
    cfg = cfg.replace(
        "http {",
        "http { client_body_temp_path body; proxy_temp_path proxy; fastcgi_temp_path fastcgi; scgi_temp_path scgi; uwsgi_temp_path uwsgi;",
    )
    path = tmp / "local.conf"
    path.write_text(cfg)
    nginx = [
        shutil.which("nginx"),
        "-p",
        str(tmp),
        "-e",
        "stderr",
        "-c",
        str(path),
        "-g",
        "daemon off;",
    ]
    sp.run(nginx + ["-t"], check=True)
    unit = (
        (up / "pocketbridge.service").read_text().split("ExecStart=")[1].splitlines()[0]
    )
    unit = unit.replace("127.0.0.1:8008", f"127.0.0.1:{backend}").split()
    unit[0] = sys.executable
    if "--no-control-socket" in sp.check_output(unit[:3] + ["--help"], text=True):
        unit.insert(3, "--no-control-socket")
    env = dict(os.environ, DB_PATH=str(tmp / "db"))
    env.update(dict(s.split("=") for s in codes[0].splitlines()))
    with sp.Popen(unit, cwd=up, env=env) as server, sp.Popen(nginx) as proxy:
        try:
            time.sleep(1)
            assert proxy.poll() is None and server.poll() is None
            exercise(tmp, port, codes, digest)
        finally:
            proxy.terminate()
            server.terminate()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as td:
        serve(Path(td))
