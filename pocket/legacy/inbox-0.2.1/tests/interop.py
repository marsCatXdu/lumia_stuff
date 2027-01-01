"""Exercise the Java envelope, actual relay and packaged worker with simulated Windows services."""

import base64
import hashlib
import json
import subprocess as sp
import sys
import tempfile
import threading
import urllib.request
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, make_server

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pair import credentials
from server.relay import Relay


class Quiet(WSGIRequestHandler):
    def log_message(self, *a):
        pass


def get_package(tmp, private_app=None):
    app = private_app or ROOT / "wp/build/PocketInbox.appx"
    with zipfile.ZipFile(app) as z:
        assert z.testzip() is None
        manifest = ET.fromstring(z.read("AppxManifest.xml"))
        assert manifest.find(".//{*}Application").get("StartPage") == "default.html"
        assert manifest.find(".//{*}Extension").get("StartPage") == "worker.js"
        assert manifest.find(".//{*}Task").get("Type") == "timer"
        blockmap = ET.fromstring(z.read("AppxBlockMap.xml"))
        assert {n.get("Name").replace("\\", "/") for n in blockmap} == set(
            z.namelist()
        ) - {
            "AppxBlockMap.xml",
            "[Content_Types].xml",
        }
        for entry in blockmap:
            path = entry.get("Name").replace("\\", "/")
            data = z.read(path)
            assert len(data) == int(entry.get("Size"))
            expected = [
                base64.b64encode(hashlib.sha256(data[i : i + 65536]).digest()).decode()
                for i in range(0, len(data), 65536)
            ]
            assert [b.get("Hash") for b in entry] == expected
            if path.endswith(".js"):
                if not private_app or path != "endpoint.js":
                    assert data == (ROOT / "wp/src" / path).read_bytes()
                (tmp / path).write_bytes(data)


def fixtures(tmp, codes):
    _, a, w = codes
    payloads = [
        {
            "app": "Chat",
            "package": "org.demo.chat",
            "title": "Hello 🌊 你好 " + str(i),
            "body": "First line\n<text> & 'quotes' • こんにちは",
            "at": 1798684800000 + i * 60000,
        }
        for i in range(35)
    ]
    lines = "\n".join([a] + [json.dumps(m, ensure_ascii=False) for m in payloads])
    sp.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-d",
            str(tmp),
            str(ROOT / "android/src/org/pocketbridge/sender/Wire.java"),
            str(ROOT / "tests/WireFixture.java"),
        ],
        check=True,
    )
    result = sp.run(
        ["java", "-cp", str(tmp), "org.pocketbridge.sender.WireFixture"],
        input=lines,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )
    return a, w, payloads, result.stdout.splitlines()


def sha(token):
    return hashlib.sha256(token.encode()).hexdigest()


def exercise(tmp, endpoint=None, codes=None):
    get_package(tmp)
    a, w, expected, boxes = fixtures(tmp, codes or credentials("8.8.8.8"))
    send = a.split("/")[2]
    read = w.split("/")[2]
    external = endpoint
    if external:
        import ssl

        assert external.startswith("https://127.0.0.1:")
        tls = ssl.create_default_context(cafile=str(tmp / "loop.crt"))
        client = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=tls)
        )
        base = external + "/v1/events"
    else:
        http = make_server(
            "127.0.0.1", 0, Relay(tmp / "db", sha(send), sha(read)), handler_class=Quiet
        )
        threading.Thread(target=http.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{http.server_port}/v1/events"
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def exchange(suffix, token, data=None):
        req = urllib.request.Request(
            base + suffix,
            data,
            {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
        )
        with client.open(req, timeout=5) as r:
            return json.load(r)

    for i, b in enumerate(boxes):
        assert set(json.loads(b)) == {"id", "box"}
        assert exchange("", send, b.encode())["seq"] == i + 1
    assert exchange("", send, boxes[-1].encode())["seq"] == 35
    pages = [exchange("?after=" + str(n), read) for n in (0, 32, 35)]
    if not external:
        http.shutdown()
        http.server_close()
    test = {"code": w, "expected": expected, "pages": pages}
    sp.run(
        ["node", str(ROOT / "tests/worker.test.js"), str(tmp)],
        input=json.dumps(test),
        text=True,
        check=True,
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        exercise(Path(directory))
