import base64
import concurrent.futures
import hashlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pair import credentials
from server import relay


def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()


WRITE, READ = "a" * 32, "b" * 32


def evt(n):
    return {"id": f"{n:032x}", "box": base64.b64encode(os.urandom(44)).decode()}


class TestRelay(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "relay.sqlite"
        self.app = relay.Relay(self.path, digest(WRITE), digest(READ))

    def call(
        self, method, token=None, query="", data=b"", path="/v1/events", ctype="application/json"
    ):
        if isinstance(data, dict):
            data = json.dumps(data).encode()
        status = []
        body = b"".join(
            self.app(
                dict(
                    REQUEST_METHOD=method,
                    PATH_INFO=path,
                    HTTP_AUTHORIZATION=("Bearer " + token) if token else "",
                    QUERY_STRING=query,
                    CONTENT_TYPE=ctype,
                    CONTENT_LENGTH=str(len(data)),
                    **{"wsgi.input": io.BytesIO(data)},
                ),
                lambda s, h: status.append((int(s.split()[0]), dict(h))),
            )
        )
        self.assertEqual(status[0][1]["Cache-Control"], "no-store")
        return status[0][0], json.loads(body)

    def post(self, e):
        return self.call("POST", WRITE, data=e)

    def get(self, c=0):
        return self.call("GET", READ, query="after=" + str(c))

    def test_scope(self):
        for bad in (None, WRITE, "x" * 32, READ + "x"):
            self.assertEqual(self.call("GET", bad, "after=0")[0], 401)
        for bad in (None, READ):
            self.assertEqual(self.call("POST", bad, data=evt(1))[0], 401)
        self.assertEqual(self.call("DELETE", READ)[0], 405)
        self.assertEqual(self.call("GET", path="/health"), (200, {"ok": True}))
        self.assertEqual(self.call("GET", READ, path="/")[0], 404)

    def test_rejections(self):
        for x in (
            b"bad",
            b"{}",
            b'{"id":[],"box":2}',
            b'{"plaintext":"bad"}',
            {"id": "invalid", "box": evt(1)["box"]},
            {"id": "0" * 32, "box": "!!"},
            dict(evt(1), title="fail"),
            b"[" * 1300 + b"]" * 1300,
        ):
            self.assertEqual(self.post(x)[0], 400)
        self.assertEqual(self.post(b"x" * 13000)[0], 413)
        self.assertEqual(self.call("POST", WRITE, data=evt(1), ctype="text/plain")[0], 415)
        for c in ("-1", "1&after=2", "0 OR 1", "1" * 16):
            self.assertEqual(self.get(c)[0], 400)
        self.assertEqual(self.get(1)[0], 409)
        self.assertFalse(self.get()[1]["items"])

    def test_concurrent_retry(self):
        e = evt(1)
        with concurrent.futures.ThreadPoolExecutor(max_workers=6) as ex:
            results = list(ex.map(self.post, [e] * 20))
        self.assertEqual(sum(code == 201 for code, _ in results), 1)
        self.assertTrue(all(r["seq"] == 1 for _, r in results))
        self.assertEqual(self.post(evt(1))[0], 409)
        self.assertEqual(len(self.get()[1]["items"]), 1)

    def test_pages_and_restart(self):
        for i in range(39):
            self.assertEqual(self.post(evt(i)), (201, {"seq": i + 1}))
        first = self.get()[1]
        self.assertTrue(first["more"])
        self.assertEqual([r["seq"] for r in first["items"]], list(range(1, 33)))
        self.app = relay.Relay(self.path, digest(WRITE), digest(READ))
        second = self.get(32)[1]
        self.assertEqual(first["stream"], second["stream"])
        self.assertFalse(second["more"])
        self.assertEqual([r["seq"] for r in second["items"]], list(range(33, 40)))
        self.assertFalse(self.get(39)[1]["items"])

    def test_expiry_and_high_water(self):
        with patch.object(relay, "MAX_ROWS", 2):
            for i in range(4):
                self.post(evt(i))
            page = self.get()[1]
            self.assertEqual((page["floor"], len(page["items"])), (2, 2))
        with patch.object(relay.time, "time", return_value=time.time() + 8 * 86400):
            self.app.sweep()
        self.assertEqual(self.get()[1]["floor"], 4)
        self.assertEqual(self.post(evt(5)), (201, {"seq": 5}))

    def test_pairing(self):
        env, a, w = credentials("8.8.8.8")
        self.assertNotEqual(a.split("/")[2], w.split("/")[2])
        self.assertEqual(a.split("/")[3], w.split("/")[3])
        for secret in (a.split("/")[2], w.split("/")[2], a.split("/")[3]):
            self.assertNotIn(secret, env)
        with self.assertRaises(ValueError):
            credentials("127.0.0.1")


if __name__ == "__main__":
    unittest.main()
