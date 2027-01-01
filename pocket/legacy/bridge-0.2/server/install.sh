#!/bin/bash
# Fedora Server. Run from the upload directory created by prepare.py.
set -euo pipefail
umask 077
die() { echo "Pocket Bridge: $*" >&2; exit 1; }
[[ $EUID == 0 && $# == 0 ]] || die "Usage: sudo bash install.sh  (inside the generated upload directory)"
cd "$(dirname "$0")"
# shellcheck source=/dev/null
source /etc/os-release
[[ $ID == fedora && ! -e /run/ostree-booted ]] || die "Use DNF-managed Fedora Server."
if [[ ${VERSION_ID:-} == 38 ]]; then
    echo 'Warning: Fedora 38 no longer gets security updates. Upgrade before public use.' >&2
fi
for f in port relay.env tls.crt tls.key ca.pem private.nginx relay.py pocketbridge.service \
         pocketbridge-prune.timer pocketbridge-prune.service pocketbridge-https.service; do
    [[ -s $f && ! -L $f ]] || die "Missing or invalid $f. Upload the complete generated upload directory."
done
if [[ -e /etc/nginx/conf.d/pocketbridge.conf || -e /etc/systemd/system/pocketbridge-renew.timer ]]; then
    die "An older public-certificate installation exists. Leave it intact and review the migration notes."
fi
if [[ -e /etc/pocketbridge/relay.env ]] && ! cmp -s relay.env /etc/pocketbridge/relay.env; then
    die "Existing pairing differs. Refusing to overwrite it."
fi

# The previous Fedora installer normally installed these before its Certbot error.
# Avoid refreshing retired repositories when everything needed is already present.
packages=()
[[ -x /usr/bin/python3 ]] || packages+=(python3)
[[ -x /usr/sbin/nginx ]] || packages+=(nginx)
if ! /usr/bin/python3 -I -c 'import gunicorn' >/dev/null 2>&1; then packages+=(python3-gunicorn); fi
command -v useradd >/dev/null || packages+=(shadow-utils)
command -v ip >/dev/null || packages+=(iproute)
command -v curl >/dev/null || packages+=(curl)
command -v getenforce >/dev/null && command -v getsebool >/dev/null || packages+=(libselinux-utils)
command -v restorecon >/dev/null && command -v setsebool >/dev/null || packages+=(policycoreutils)
if (( ${#packages[@]} )); then
    echo "Required Fedora packages: ${packages[*]}"
    dnf -y install "${packages[@]}" || die "Package installation failed. On Fedora 38, move to a supported Fedora release."
fi
/usr/bin/python3 -I -m gunicorn --version
port=$(cat port)
[[ "$port" =~ ^[1-9][0-9]{3,4}$ ]] || die "Invalid port"
(( port >= 1024 && port <= 65535 && port != 8008 )) || die "Invalid port"
ip=$(/usr/bin/python3 -I - <<'PY'
from pathlib import Path
import ipaddress, re, ssl, sys
if sys.version_info < (3,11): sys.exit("Need Python 3.11 or newer")
m = re.fullmatch(r"RELAY_IP=([0-9.]+)\nSEND_SHA=([a-f0-9]{64})\nREAD_SHA=([a-f0-9]{64})\n?", Path("relay.env").read_text("ascii"))
if not m or m[2] == m[3]: sys.exit("Invalid relay.env")
ip = ipaddress.IPv4Address(m[1])
if not ip.is_global or ip.is_multicast: sys.exit("Use a public IPv4 address")
# Exercise the certificate chain, key, IP SAN and expiry in memory before replacing any files.
server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
server.load_cert_chain("tls.crt","tls.key")
client = ssl.create_default_context(cafile="ca.pem")
a,b = ssl.MemoryBIO(), ssl.MemoryBIO()
c,d = ssl.MemoryBIO(), ssl.MemoryBIO()
peers = [client.wrap_bio(a,b,server_hostname=str(ip)), server.wrap_bio(c,d,server_side=True)]
for _ in range(20):
    done = 0
    for obj in peers:
        try:
            obj.do_handshake()
            done += 1
        except ssl.SSLWantReadError: pass
    if done == 2: break
    if b.pending: c.write(b.read())
    if d.pending: a.write(d.read())
else: sys.exit("TLS self-test failed")
print(ip)
PY
)
echo "Private HTTPS endpoint: https://$ip:$port/health"
if [[ ! -f /etc/pocketbridge/port || $(cat /etc/pocketbridge/port) != "$port" ]]; then
    /usr/bin/python3 -I - "$port" <<'PY'
import os, socket, sys
for ip, port in [("0.0.0.0",int(sys.argv[1])), ("127.0.0.1",8008)]:
    if port == 8008 and os.path.exists("/etc/pocketbridge/port"): continue
    with socket.socket() as s:
        try: s.bind((ip,port))
        except OSError as e: sys.exit(f"Cannot listen on {ip}:{port}: {e}")
PY
fi
selinux=0
if [[ $(getenforce) != Disabled ]]; then
    selinux=1
    if ! getsebool httpd_can_network_relay | grep -F -- '--> on' >/dev/null &&
       ! getsebool httpd_can_network_connect | grep -F -- '--> on' >/dev/null; then
        echo "nginx needs to proxy to 127.0.0.1:8008. This enables proxy connections for the host's web server domain."
        read -rp 'Enable httpd_can_network_relay persistently? [y/N] ' answer
        if [[ $answer == [yY] ]]; then setsebool -P httpd_can_network_relay on; fi
    fi
    if [[ $port != 8443 ]]; then
        echo "Check that SELinux permits nginx to bind TCP $port. Port 8443 is recommended."
    fi
fi
if ! id pocketbridge >/dev/null 2>&1; then
    useradd --system --user-group --no-create-home --home-dir /var/lib/pocketbridge --shell /usr/sbin/nologin pocketbridge
fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
base=/opt/pocketbridge
units=/etc/systemd/system
conf=/etc/nginx/pocketbridge-private.conf
keys=/etc/nginx/pocketbridge-tls
sed -e "s/@IP@/$ip/g" -e "s/@PORT@/$port/g" private.nginx > "$work/nginx.conf"
if /usr/bin/python3 -I -m gunicorn --help | grep -F -- '--no-control-socket' >/dev/null; then
    sed 's/-m gunicorn /-m gunicorn --no-control-socket /' pocketbridge.service > "$work/pocketbridge.service"
else
    cp pocketbridge.service "$work/pocketbridge.service"
fi
install -d -m 755 "$base"
install -d -m 700 /etc/pocketbridge "$keys"
install -m 600 relay.env port ca.pem /etc/pocketbridge/
install -m 600 tls.crt tls.key "$keys/"
install -m 644 relay.py "$base/relay.py"
install -m 644 "$work/nginx.conf" "$conf"
install -m 644 "$work/pocketbridge.service" pocketbridge-https.service pocketbridge-prune.service pocketbridge-prune.timer "$units/"
if ((selinux)); then
    restorecon -R "$base" /etc/pocketbridge "$keys" "$conf"
    restorecon "$units"/pocketbridge{,-https,-prune}.service "$units"/pocketbridge-prune.timer
fi
/usr/sbin/nginx -t -c "$conf"
# Running nginx -t as root can give a new PID file the wrong type.
if (( selinux )) && [[ -f /run/nginx-pocketbridge.pid ]]; then restorecon /run/nginx-pocketbridge.pid; fi
systemctl daemon-reload
systemctl enable pocketbridge.service pocketbridge-https.service pocketbridge-prune.timer
systemctl restart pocketbridge.service
# Avoid reporting transient connection refusals while a service is starting.
health() {
    if ! curl -fsS --noproxy '*' --connect-timeout 3 --max-time 8 --retry 5 --retry-connrefused --retry-delay 1 "$@" 2>"$work/curl-error" >"$work/result"; then
        cat "$work/curl-error" >&2
        return 1
    fi
    grep -Fxq '{"ok":true}' "$work/result"
}
health http://127.0.0.1:8008/health || die "Backend failed. See journalctl -u pocketbridge."
systemctl restart pocketbridge-https.service
systemctl start pocketbridge-prune.timer
health --cacert ca.pem --connect-to "$ip:$port:127.0.0.1:$port" "https://$ip:$port/health" ||
    die "Private TLS check failed. Inspect journalctl -u pocketbridge-https and SELinux denials."
echo
if command -v firewall-cmd >/dev/null && firewall-cmd --state >/dev/null 2>&1; then
    active=$(firewall-cmd --get-active-zones)
    printf 'Active firewalld zones:\n%s\n' "$active"
    ip -4 route show default || true
    read -rp "External zone to open $port/tcp now and permanently (Enter skips): " zone
    if [[ -n $zone ]]; then
        [[ $zone =~ ^[a-zA-Z0-9_.-]+$ ]] || die "Invalid zone"
        awk 'NF && /^[^[:space:]]/ {print $1}' <<<"$active" | grep -Fx -- "$zone" >/dev/null || die "Choose an active zone"
        firewall-cmd --permanent --zone="$zone" --list-ports >/dev/null
        firewall-cmd --zone="$zone" --add-port="$port/tcp"
        firewall-cmd --permanent --zone="$zone" --add-port="$port/tcp"
    fi
else
    echo "firewalld inactive. Check the host firewall for TCP $port."
fi
echo "Local HTTPS passed. Allow TCP $port at the VPS provider and check from your PC using ready/ca.pem."
