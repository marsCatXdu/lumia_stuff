"""Run the actual installer in temporary trees with a stub service manager.
No privileged commands or network operations are issued here.
"""

import stat
import subprocess
import tempfile
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "relay"
SCRIPT = (SRC / "install.sh").read_text()
UNIT = (SRC / "pocketbridge.service").read_text()
SHIMS = r"""
id() {
 case "$1" in
  -u) echo 999;;
  -gn) echo pocketbridge;;
 esac
 return 0
}
useradd(){ return 90; }
restorecon(){ :; }
sleep(){ :; }
systemctl(){
 echo "systemctl $*" >> "$LOG"
 case "$1" in
  cat|is-active|is-enabled) [[ $TEST_MODE != new ]] 2>/dev/null || return 1;;
 esac
 return 0
}
ip(){ echo 'default via 10.0.0.1 dev ens3'; }
firewall-cmd(){
 echo "firewall-cmd $*" >> "$LOG"
 case "$*" in
  --get-zone-of-interface=ens3) echo public;;
  *--query-port=*) return 1;;
 esac
 return 0
}
"""


def run(case, mode="migrate", fail=False, fw="skip", occupied=False):
    with tempfile.TemporaryDirectory(prefix="pbtest-") as tmp:
        root = Path(tmp)

        def f(name):
            return root / name.lstrip("/")

        def put(name, body=""):
            file = f(name)
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(body)
            return file

        def localize(s):
            for stem in ("/etc/", "/var/", "/opt/", "/run/"):
                s = s.replace(stem, tmp + stem)
            return s

        f("/run/systemd/system").mkdir(parents=True)
        f("/etc/systemd/system").mkdir(parents=True)
        put("/etc/os-release", "ID=fedora\nVERSION_ID=38\n")
        put("/input/service", localize(UNIT))
        put("/input/config", "new server config")
        unit = f("/etc/systemd/system/pocketbridge.service")
        db = f("/var/lib/pocketbridge/inbox.sqlite")
        if mode != "new":
            put("/var/lib/pocketbridge/inbox.sqlite", "previous inbox")
            put("/var/lib/pocketbridge/inbox.sqlite-wal", "previous wal")
            if mode == "migrate":
                unit.write_text("ExecStart=gunicorn relay:create_app()\n")
                put(
                    "/etc/systemd/system/pocketbridge-https.service",
                    localize("ExecStart=nginx -c /etc/nginx/pocketbridge-private.conf"),
                )
                for file in [
                    "systemd/system/pocketbridge-prune.service",
                    "systemd/system/pocketbridge-prune.timer",
                    "nginx/pocketbridge-private.conf",
                    "nginx/pocketbridge-tls/tls.crt",
                    "nginx/pocketbridge-tls/tls.key",
                    "pocketbridge/relay.env",
                    "pocketbridge/port",
                    "pocketbridge/ca.pem",
                ]:
                    put("/etc/" + file, "existing")
            else:
                unit.write_text(localize(UNIT) + "\n# previous\n")
                put("/opt/pocketbridge/pocketbridge", "original server").chmod(0o755)
                put("/etc/pocketbridge/server.json", "original config")
            old = unit.read_bytes()
        stub = put(
            "/staging/relay",
            "#!/bin/bash\nif [[ $1 == preflight ]];then exit "
            + str(int(occupied))
            + ";fi\necho 'health' >> \"$LOG\"\nexit "
            + str(int(fail))
            + "\n",
        )
        stub.chmod(0o700)
        env = dict(LOG=str(f("log")), TEST_MODE=mode, PATH="/usr/bin:/bin")
        proc = subprocess.run(
            [
                "/bin/bash",
                "-c",
                SHIMS + localize(SCRIPT),
                "test",
                str(f("/input")),
                mode,
                "8443",
                fw,
                str(stub),
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        log = f("log").read_text()
        if occupied:
            assert (
                proc.returncode
                and not unit.exists()
                and not f("/etc/pocketbridge").exists()
            ), proc
            print("PASS", case)
            return
        assert (proc.returncode != 0) == fail, (proc.stdout, proc.stderr, log)
        backup = next(f("/var/backups/pocketbridge").iterdir())
        assert stat.S_IMODE(backup.stat().st_mode) == 0o700
        config = f("/etc/pocketbridge/server.json")
        if mode != "new":
            assert (backup / "pocketbridge.service").read_bytes() == old
            assert (
                db.read_text()
                == (backup / "inbox.sqlite").read_text()
                == "previous inbox"
            )
            assert (backup / "inbox.sqlite-wal").read_text() == "previous wal"
            if mode == "migrate":
                assert (backup / "legacy" / "tls.key").read_text() == "existing"
        if fail:
            assert unit.read_bytes() == old
            assert "systemctl start pocketbridge.service" in log
            if mode == "migrate":
                assert (
                    not config.exists()
                    and "systemctl start pocketbridge-https.service" in log
                )
            else:
                assert (
                    config.read_text() == "original config"
                    and f("/opt/pocketbridge/pocketbridge").read_text()
                    == "original server"
                )
            assert "--add-port" not in log
        else:
            assert (
                unit.read_text() == localize(UNIT)
                and config.read_text() == "new server config"
            )
            assert (
                stat.S_IMODE(config.stat().st_mode) == 0o600
                and "Pocket Bridge ready on TCP" in proc.stdout
            )
            assert not f("/etc/pocketbridge/.initial-setup").exists()
            if mode == "migrate":
                assert log.index("health") < log.index(
                    "systemctl disable pocketbridge-https.service"
                )
            if fw == "skip":
                assert "firewall-cmd" not in log
            else:
                assert (
                    log.count("--add-port=8443/tcp") == 2
                    and "--zone=public --permanent --add-port=8443/tcp" in log
                )
                assert log.index("health") < log.index("--add-port")
        print("PASS", case)


if __name__ == "__main__":
    run("new service and single runtime/permanent rule", "new", fw="auto")
    run("busy port refused before changes", "new", occupied=True)
    run("legacy service backup and handoff")
    run("migration rolls back on failed local health", fail=True, fw="auto")
    run("existing standalone update", "update")
    run("standalone update rolls back on failed local health", "update", True)
