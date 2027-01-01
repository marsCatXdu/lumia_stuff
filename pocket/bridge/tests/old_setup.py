"""Optional test. Supply the path to an unmodified Pocket Bridge 0.2 source tree."""

import hashlib
import http.client
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from legacy import Relay

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
from pair import credentials
from prepare import build


def run(t):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    ip = "8.8.8.8"
    env, a, w = credentials(ip)
    (t / "original.env").write_text(env)
    build(ip, port, t / "original.env", t / "ready")
    src = t / "ready/upload"
    for target, files in [
        ("etc/pocketbridge", ["relay.env", "port", "ca.pem"]),
        ("etc/nginx/pocketbridge-tls", ["tls.key", "tls.crt"]),
    ]:
        (t / target).mkdir(parents=True)
        for file in files:
            shutil.copy(src / file, t / target / file)
    db = t / "var/lib/pocketbridge/inbox.sqlite"
    db.parent.mkdir(parents=True)
    sha = lambda v: hashlib.sha256(v.split("/")[2].encode()).hexdigest()
    old = Relay(db, sha(a), sha(w))
    original = old.pull("after=0")[1]
    subprocess.run(
        [
            "go",
            "test",
            "-tags",
            "netgo osusergo sqlite_omit_load_extension",
            "-count=1",
            "./relay",
            "-run",
            "^TestRealLegacyFiles$",
        ],
        cwd=BASE,
        env=dict(os.environ, PB_LEGACY_FIXTURE=str(t)),
        check=True,
    )
    cfg = json.loads((t / "converted.json").read_bytes())
    assert (
        cfg["Key"] == (src / "tls.key").read_text()
        and cfg["Cert"] == (src / "tls.crt").read_text()
    )
    assert cfg["SendSHA"] == sha(a) and cfg["ReadSHA"] == sha(w)
    srv = subprocess.Popen(
        [BASE / "dist/pocketbridge", "serve", t / "converted.json", db]
    )
    try:
        for i in range(80):
            if srv.poll() != None:
                raise RuntimeError("Unexpected server exit")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                    break
            except OSError:
                time.sleep(0.05)
        for suite in ("ECDHE-RSA-AES128-SHA", "ECDHE-RSA-AES128-GCM-SHA256"):
            ctx = ssl.create_default_context(cafile=str(src / "ca.pem"))
            ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_2
            ctx.set_ciphers(suite)
            ctx.set_ecdh_curve("prime256v1")
            conn = http.client.HTTPSConnection(ip, port, context=ctx, timeout=4)
            conn.sock = ctx.wrap_socket(
                socket.create_connection(("127.0.0.1", port), timeout=4),
                server_hostname=ip,
            )
            assert conn.sock.cipher()[0] == suite
            conn.request(
                "GET",
                "/v1/events?after=0",
                headers={"Authorization": "Bearer " + w.split("/")[2]},
            )
            res = conn.getresponse()
            assert res.status == 200 and json.loads(res.read()) == original
            conn.close()
            print(
                "PASS 0.2 CA, PKCS8 key, IP, reader, stream, TLS 1.2 and P-256", suite
            )
    finally:
        srv.terminate()
        srv.wait(12)


with tempfile.TemporaryDirectory() as tmp:
    run(Path(tmp))
