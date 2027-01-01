"""Local HTTP echo for a Lumia test. Python 3.8+, no dependencies."""
import argparse
import csv
import ipaddress
import re
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from uuid import uuid4

ROUTE = re.compile(r"/pulse/([a-f0-9]{32})/([a-f0-9]{32})")


class Echo(BaseHTTPRequestHandler):
    def do_POST(self):
        match = re.fullmatch(r"/log/([a-f0-9]{32})", self.path)
        if not match:
            return self.send_error(404)
        if "Transfer-Encoding" in self.headers:
            return self.send_error(400)
        try:
            size = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return self.send_error(400)
        if not 0 < size <= 2 * 1024 * 1024:
            return self.send_error(413)
        data = self.rfile.read(size)
        try:
            body = data.decode("utf-8-sig")
        except UnicodeError:
            return self.send_error(400)
        if (len(data) != size or not body or
                not re.match(r"^\d+\tBEGIN\t(OS|DEV)_(LOCAL|HTTP)\t", body) or
                any(not re.fullmatch(r"\d{15,19}\t[A-Za-z_]{2,64}\t[A-Za-z0-9_ .]{1,150}\t\d{1,10}", line)
                    for line in body.splitlines())):
            return self.send_error(400)
        run = match.group(1)
        name = "run-" + run + "-" + uuid4().hex[:8] + ".tsv"
        path = self.server.path.parent / name
        with path.open("x", encoding="utf-8", newline="") as f:
            f.write(body)
        print("Saved", path, flush=True)
        self.reply(("saved " + run).encode("ascii"))

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def log_message(self, fmt, *args):
        pass

    def do_GET(self):
        match = ROUTE.fullmatch(self.path)
        if self.path == "/":
            body = b"Lumia test endpoint ready. Use the phone app to start a run."
        elif match:
            run, request = match.groups()
            with self.server.guard:
                now = time.monotonic()
                utc = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
                previous = self.server.seen.get(run)
                gap = "" if previous is None else f"{now - previous:.3f}"
                self.server.seen[run] = now
                with self.server.path.open("a", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerow((utc, run, request, gap))
                print(f"{utc}   {run[:8]}   {request[:8]}   gap {gap or '-'} s", flush=True)
            body = ("ok " + request).encode("ascii")
        else:
            self.send_error(404)
            return
        self.reply(body)

    def reply(self, body):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def make_server(ip, port, path):
    path = Path(path)
    if not path.exists() or path.stat().st_size == 0:
        with path.open("w", newline="", encoding="utf-8") as f:
            csv.writer(f).writerow(("received_utc", "run", "request", "gap_s"))
    server = ThreadingHTTPServer((ip, port), Echo)
    server.path = path
    server.guard = threading.Lock()
    server.seen = {}
    return server


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("ip", type=ipaddress.IPv4Address, help="PC's private Wi-Fi or Ethernet IPv4 address")
    p.add_argument("--port", default=8765, type=int)
    p.add_argument("--log", type=Path, default=Path("arrivals.csv"))
    args = p.parse_args()
    if not (args.ip.is_loopback or any(args.ip in ipaddress.ip_network(cidr) for cidr in
                                      ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))):
        p.error("Choose the PC's private LAN address.")
    with make_server(str(args.ip), args.port, args.log) as server:
        print(f"Phone URL    http://{args.ip}:{server.server_port}", flush=True)
        print("GETs show arrivals. Send timing log on the phone for results. Ctrl+C to stop.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
