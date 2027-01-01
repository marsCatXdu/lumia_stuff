"""Generate disposable Android/relay fixtures. Pass the Pocket Bridge 0.2.1 source directory."""

import json
import sys
import tempfile
import threading
import urllib.request as http
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "tests"))
from interop import Quiet, Relay, credentials, fixtures, make_server, sha

with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    a, w, payloads, boxes = fixtures(p, credentials("8.8.8.8"))
    token = a.split("/")[2]
    read = w.split("/")[2]
    srv = make_server(
        "127.0.0.1", 0, Relay(p / "db", sha(token), sha(read)), handler_class=Quiet
    )
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_port}/v1/events"
    client = http.build_opener(http.ProxyHandler({}))

    def send(path, t, data=None):
        req = http.Request(
            base + path,
            data,
            {"Authorization": "Bearer " + t, "Content-Type": "application/json"},
        )
        with client.open(req, timeout=4) as stream:
            return json.load(stream)

    for i, box in enumerate(boxes):
        assert send("", token, box.encode())["seq"] == i + 1
    pages = [send("?after=" + str(n), read) for n in (0, 32, 35)]
    srv.shutdown()
    srv.server_close()
    state = dict(
        version=1,
        pair=w,
        stream=pages[0]["stream"],
        cursor=32,
        items=list(reversed(pages[0]["items"])),
        missing=0,
        clipped=0,
        lastOK=0,
        lastAttempt=0,
        lastBackground=0,
        error="",
        more=True,
    )
    print(json.dumps(dict(saved=state, pages=pages, expected=payloads)))
