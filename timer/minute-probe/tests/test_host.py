"""Host integration tests. From the kit root, run python3 tests/test_host.py."""
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import csv
from pathlib import Path
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build
import probe_server


@contextmanager
def endpoint(folder):
    server = probe_server.make_server("127.0.0.1", 0, folder / "arrivals.csv")

    class Faults(probe_server.Echo):
        def do_GET(self):
            if self.server.fault == "bad":
                self.reply(b"wrong id")
            elif self.server.fault == "timeout":
                time.sleep(10)
            elif self.server.fault == "status":
                self.send_error(503)
            else:
                super().do_GET()

    server.RequestHandlerClass = Faults
    server.fault = ""
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, "http://127.0.0.1:" + str(server.server_port)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def exercise(folder):
    compiler, runtime = build.compilers()
    target = folder / "TestHost.exe"
    build.run(*compiler, "-define:HOST_TEST", "-out:" + str(target), "tests/AgentHost.cs",
              *sorted((ROOT / "MinuteAgent").glob("*.cs")))
    env = os.environ.copy()
    env.update({"NO_PROXY":"localhost,127.0.0.1","no_proxy":"localhost,127.0.0.1",
                "HOME":str(folder), "XDG_DATA_HOME":str(folder)})
    with endpoint(folder) as (server, url):
        for scenario, fault, result in [
                ("os-local", "", "LOCAL"), ("dev-local", "", "LOCAL"),
                ("dev-reject-local", "", "LOCAL"), ("stale", "", "STALE"),
                ("os-http", "", "OK"), ("dev-http", "", "OK"),
                ("os-mismatch", "bad", "BAD_REPLY"), ("os-503", "status", "NET_WebException"),
                ("dev-timeout", "timeout", "TIMEOUT")]:
            server.fault = fault
            subprocess.run([*runtime, str(target), url, scenario, result], check=True, env=env, timeout=20)
        with (folder / "arrivals.csv").open(newline="", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == 2 and all(r["gap_s"] == "" for r in rows)
        logs = list(folder.glob("run-*.tsv"))
        assert len(logs) == 1
        assert rows[0]["request"] in logs[0].read_text()
        server.fault = ""
        for suffix, data in [("/wrong", None), ("/log/" + "f"*32, b"invalid")]:
            try:
                urllib.request.urlopen(url + suffix, data, timeout=3)
            except urllib.error.HTTPError as e:
                assert e.code == (404 if data is None else 400)
            else:
                raise AssertionError(suffix)
        print("PASS echo request matching, export validation and invalid paths")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        exercise(Path(d))
