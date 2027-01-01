"""All requests go to loopback. The sample profile IP is a certificate name only."""

import base64
import hashlib
import http.client
import io
import json
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from legacy import Relay

BASE = Path(__file__).resolve().parents[1]


def worker(*args):
    data = b"".join(base64.b64encode(s.encode()) + b"\n" for s in args)
    p = subprocess.run([BASE / "dist/setup-test"], input=data, capture_output=True)
    out = [base64.b64decode(x).decode() for x in p.stdout.splitlines()]
    assert p.returncode == 0, (p.returncode, out[:1], p.stderr[:200])
    return out


def run(t):
    ip = "8.8.8.8"
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    profile, cfg, a, w = worker("new", ip, str(port))
    config = json.loads(cfg)
    root = base64.b64decode(config["Root"])
    fp = hashlib.sha256(root).hexdigest().upper()
    assert worker("validate", profile) == [fp]
    assert all(
        x not in cfg for x in [a.split("/")[2], w.split("/")[2], w.split("/")[3]]
    )
    assert a.split("/")[3] == w.split("/")[3]
    (t / "relay.txt").write_text(profile)
    (t / "wrong.txt").write_text(worker("new", ip, str(port))[0])
    (t / "server.json").write_text(cfg)
    java = ["java", "-cp", str(t), "org.pocketbridge.sender."]
    subprocess.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-d",
            str(t),
            *map(str, (BASE / "tests/java").glob("*.java")),
        ],
        check=True,
    )
    data = [
        dict(
            app="Chat",
            package="org.demo.chat",
            title=f"Hello 🌊 你好 {i}",
            body="First line\n<text> & 'quotes' • こんにちは",
            at=1798684800000 + i,
        )
        for i in range(35)
    ]
    packets = subprocess.check_output(
        [*java[:-1], java[-1] + "WireFixture"],
        input=(
            a + "\n" + "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in data)
        ).encode(),
    ).splitlines()
    db = t / "inbox.sqlite"
    old = Relay(db, config["SendSHA"], config["ReadSHA"])
    for packet in packets[:32]:
        assert (
            old.push(
                {
                    "wsgi.input": io.BytesIO(packet),
                    "CONTENT_LENGTH": str(len(packet)),
                    "CONTENT_TYPE": "application/json",
                }
            )[0]
            == 201
        )
    page0 = old.pull("after=0")[1]
    assert len(page0["items"]) == 32
    print(
        "PASS original Android Java encryption, pairing format and previous SQLite inbox"
    )
    ct = ssl.create_default_context(cadata=root)
    ct.maximum_version = ssl.TLSVersion.TLSv1_2
    ct.minimum_version = ssl.TLSVersion.TLSv1_2

    def req(token="", body=None, q="?after=0", ok=200):
        conn = http.client.HTTPSConnection(ip, port, context=ct, timeout=4)
        conn.sock = ct.wrap_socket(
            socket.create_connection(("127.0.0.1", port), timeout=4), server_hostname=ip
        )
        conn.request(
            "POST" if body else "GET",
            "/v1/events" + q,
            body=body,
            headers={
                "Authorization": "Bearer " + token,
                "Content-Type": "application/json",
            },
        )
        res = conn.getresponse()
        raw = res.read()
        conn.close()
        assert res.status == ok, (res.status, raw[:90])
        return json.loads(raw)

    def open_server():
        srv = subprocess.Popen(
            [BASE / "dist/pocketbridge", "serve", t / "server.json", db]
        )
        for i in range(100):
            if srv.poll() != None:
                raise RuntimeError("Unexpected exit")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    return srv
            except OSError:
                time.sleep(0.05)
        srv.terminate()
        raise RuntimeError("Startup failed")

    sender = a.split("/")[2]
    reader = w.split("/")[2]
    srv = open_server()
    try:
        subprocess.run(
            [
                *java[:-1],
                java[-1] + "PrivateProbe",
                t / "relay.txt",
                str(port),
                t / "wrong.txt",
                fp,
                f"{ip}:{port}",
            ],
            check=True,
        )
        assert req(reader) == page0
        req(sender, ok=401)
        req(reader, packets[0], "", 401)
        req(reader, q="?after=33", ok=409)
        for i, p in enumerate(packets[32:], 33):
            assert req(sender, p, "", 201) == {"seq": i}
        assert req(sender, packets[34], "", 200) == {"seq": 35}
        pages = [req(reader, q="?after=" + str(n)) for n in (0, 32, 35)]
        assert (
            pages[0]["more"] and not pages[-1]["items"] and len(pages[1]["items"]) == 3
        )
        print(
            "PASS TLS 1.2, IP certificate, unchanged stream, directional auth, retries and 32-record cursor"
        )
    finally:
        srv.terminate()
        srv.wait(12)
    srv = open_server()
    try:
        assert req(reader, q="?after=32") == pages[1]
    finally:
        srv.terminate()
        srv.wait(12)
    assert old.pull("after=32")[1] == pages[1]
    print("PASS durable restart and backward-compatible database")
    if len(sys.argv) > 1:
        saved = dict(
            version=1,
            pair=w,
            stream=page0["stream"],
            cursor=32,
            items=list(reversed(page0["items"])),
            missing=0,
            clipped=0,
            lastOK=0,
            lastAttempt=0,
            lastBackground=0,
            error="",
            more=True,
        )
        dest = Path(sys.argv[1])
        dest.write_text(json.dumps(dict(saved=saved, pages=pages, expected=data)))
        (dest.parent / "relay.txt").write_text(profile)


with tempfile.TemporaryDirectory() as d:
    run(Path(d))
