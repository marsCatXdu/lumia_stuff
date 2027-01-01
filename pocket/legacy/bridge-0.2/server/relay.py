"""Single-pair ciphertext relay. Run behind the included TLS reverse proxy."""

import base64
import binascii
import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from http import HTTPStatus

MAX_BYTES = 12288
PAGE = 32
RETENTION = 7 * 86400
MAX_ROWS = 5000
SCHEMA = """
CREATE TABLE IF NOT EXISTS stream(
 id INTEGER PRIMARY KEY CHECK (id = 1), name TEXT NOT NULL,
 high INTEGER NOT NULL, floor INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS events(
 seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, box TEXT NOT NULL, received INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS received_idx ON events(received);
"""


class Relay:
    def __init__(self, path, write_hash, read_hash):
        if (
            any(not re.fullmatch("[0-9a-f]{64}", s) for s in (write_hash, read_hash))
            or write_hash == read_hash
        ):
            raise ValueError("Need distinct send and read credential hashes")
        self.path, self.write_hash, self.read_hash = path, write_hash, read_hash
        with contextlib.closing(self.connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript(SCHEMA)
            db.execute("INSERT OR IGNORE INTO stream VALUES (1, ?, 0, 0)", (secrets.token_hex(12),))
        self.sweep()

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    @staticmethod
    def expire(db, now):
        high, floor = db.execute("SELECT high,floor FROM stream").fetchone()
        age = db.execute(
            "SELECT MAX(seq) FROM events WHERE received < ?", (now - RETENTION,)
        ).fetchone()[0]
        limit = max(high - MAX_ROWS, age or 0)
        if limit > floor:
            db.execute("DELETE FROM events WHERE seq <= ?", (limit,))
            db.execute("UPDATE stream SET floor = ?", (limit,))

    def sweep(self):
        with contextlib.closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.expire(db, int(time.time()))

    @staticmethod
    def allowed(env, digest):
        match = re.fullmatch(r"Bearer ([a-f0-9]{32})", env.get("HTTP_AUTHORIZATION", ""))
        return bool(
            match
            and hmac.compare_digest(hashlib.sha256(match[1].encode("ascii")).hexdigest(), digest)
        )

    def push(self, env):
        if env.get("CONTENT_TYPE", "").split(";")[0].lower().strip() != "application/json":
            return 415, {"error": "media"}
        length = env.get("CONTENT_LENGTH", "")
        if not re.fullmatch("[0-9]{1,6}", length) or not 1 <= int(length) <= MAX_BYTES:
            return 413, {"error": "size"}
        try:
            data = env["wsgi.input"].read(int(length))
            if len(data) != int(length):
                raise ValueError
            item = json.loads(data.decode("ascii"))
            if not isinstance(item, dict) or set(item) != {"id", "box"}:
                raise ValueError
            uid, box = item["id"], item["box"]
            if not re.fullmatch("[a-f0-9]{32}", uid):
                raise ValueError
            buf = base64.b64decode(box, validate=True)
            if not 30 <= len(buf) <= 8192 or base64.b64encode(buf).decode("ascii") != box:
                raise ValueError
        except (binascii.Error, TypeError, ValueError, RecursionError):
            return 400, {"error": "bad_envelope"}
        with contextlib.closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            now = int(time.time())
            self.expire(db, now)
            old = db.execute("SELECT seq,box FROM events WHERE id=?", (uid,)).fetchone()
            if old:
                if old[1] != box:
                    return 409, {"error": "id_conflict"}
                return 200, {"seq": old[0]}
            seq = db.execute("SELECT high+1 FROM stream").fetchone()[0]
            db.execute("INSERT INTO events VALUES(?,?,?,?)", (seq, uid, box, now))
            db.execute("UPDATE stream SET high = ?", (seq,))
            self.expire(db, now)
        return 201, {"seq": seq}

    def pull(self, query):
        match = re.fullmatch("after=(0|[1-9][0-9]{0,14})", query)
        if not match:
            return 400, {"error": "cursor"}
        after = int(match[1])
        with contextlib.closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            self.expire(db, int(time.time()))
            stream, high, floor = db.execute("SELECT name,high,floor FROM stream").fetchone()
            if after > high:
                return 409, {"error": "server_behind"}
            rows = db.execute(
                "SELECT seq,id,box FROM events WHERE seq>? ORDER BY seq LIMIT ?", (after, PAGE + 1)
            ).fetchall()
            items = [{"seq": seq, "id": uid, "box": box} for seq, uid, box in rows[:PAGE]]
            return 200, {"stream": stream, "floor": floor, "items": items, "more": len(rows) > PAGE}

    def route(self, env):
        method, path, query = (
            env.get("REQUEST_METHOD"),
            env.get("PATH_INFO"),
            env.get("QUERY_STRING", ""),
        )
        if path == "/health" and method == "GET":
            return 200, {"ok": True}
        if path != "/v1/events":
            return 404, {"error": "path"}
        if method not in ("GET", "POST"):
            return 405, {"error": "method"}
        if not self.allowed(env, self.write_hash if method == "POST" else self.read_hash):
            return 401, {"error": "auth"}
        if method == "GET":
            return self.pull(query)
        if query:
            return 400, {"error": "query"}
        return self.push(env)

    def __call__(self, env, start_response):
        try:
            code, body = self.route(env)
        except (sqlite3.Error, OSError):
            code, body = 503, {"error": "storage"}
        raw = json.dumps(body, separators=(",", ":")).encode("ascii")
        start_response(
            f"{code} {HTTPStatus(code).phrase}",
            [
                ("Content-Type", "application/json; charset=utf-8"),
                ("Cache-Control", "no-store"),
                ("X-Content-Type-Options", "nosniff"),
                ("Content-Length", str(len(raw))),
            ],
        )
        return [raw]


def create_app():
    os.umask(0o077)
    return Relay(
        os.environ.get("DB_PATH", "/var/lib/pocketbridge/inbox.sqlite"),
        os.environ["SEND_SHA"],
        os.environ["READ_SHA"],
    )


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["--prune"]:
        create_app()  # initialization enforces retention even when nobody polls
    else:
        sys.exit("Use gunicorn 'relay:create_app()' on loopback behind TLS.")
