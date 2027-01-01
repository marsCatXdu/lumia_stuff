# Private relay operations

## Existing setups and other ports

The 0.1.1 Certbot version check occurred before the previous installer created the Pocket Bridge service and certificate. If you stopped at that error, keep your existing codes and relay.env and follow the [0.2 setup](../README.md). The old setup directory does not need to be deleted. The new installer skips DNF when the needed tools are installed and has no Certbot dependency.

A **completed** 0.1 public deployment is different. The installer stops if its managed nginx include or renewal unit exists. Keep the old service and data until you have a backup and a migration plan. Review that host's nginx sites and renewals before retiring anything. A fresh maintained VPS avoids touching any shared web server. Do not disable a shared Certbot timer or overwrite an existing inbox with a different pair.

For a different port or before certificate expiry, run the following from the original folder. This issues a new private certificate. Substitute the desired port and use the matching output folder for all three devices.

```powershell
.\.venv\Scripts\python.exe prepare.py $ip --port 8443 --out replacement
scp -r .\replacement\upload "${login}:pocketbridge-02/"
ssh -t $login "cd ~/pocketbridge-02/upload && sudo bash install.sh"
py -3 check.py --out replacement
```

Use **Replace relay.txt** on Android, verify the fingerprint and turn forwarding back on. Update the Lumia using the corresponding APPX. A development deployment that requires uninstalling first loses the local inbox. Save your codes before any reinstall. The same relay.env preserves the server database. During certificate replacement the previous phone profiles will reject the new certificate. If changing ports, close the old firewall opening after confirming the new one works. The installer does not remove old rules.

## SSH and firewall checks

The VPS listens on a single public IPv4 port for this app. nginx forwards to a loopback-only Gunicorn process. Port 8008 is reserved. The private listener is a separate process with its own config and PID. Other applications on the VPS can continue to use ports 80 and 443. If your provider blocks the chosen port upstream, a local firewall rule cannot open it.

```bash
sudo systemctl status pocketbridge pocketbridge-https --no-pager
sudo journalctl -u pocketbridge -u pocketbridge-https -n 50 --no-pager
sudo nginx -t -c /etc/nginx/pocketbridge-private.conf
sudo ss -ltnp | grep -E ':(8008|8443)\b'
curl --noproxy '*' -fsS http://127.0.0.1:8008/health
ip -4 route show default
sudo firewall-cmd --get-active-zones
```

If the installer has already added the rule, no extra firewall commands are needed. With firewalld active, use the zone of the external interface. Replace 8443 if you chose another port.

```bash
read -rp "External zone: " zone
sudo firewall-cmd --zone="$zone" --add-port=8443/tcp
sudo firewall-cmd --permanent --zone="$zone" --add-port=8443/tcp
sudo firewall-cmd --zone="$zone" --query-port=8443/tcp
```

If firewalld is inactive, use the host's existing firewall manager. Avoid enabling a new firewall over SSH without first preserving SSH access. The [firewalld reference](https://firewalld.org/documentation/man-pages/firewall-cmd.html) covers active zones and persistent rules.

SELinux normally permits web servers to bind port 8443. If you choose another port, review the host's actual policy. If available, `sudo semanage port -l | grep '^http_port_t'` lists allowed HTTP ports. Prefer 8443 or another free HTTP port over changing an existing service label. For a 502 response, check `getsebool httpd_can_network_relay httpd_can_network_connect`, the nginx service journal and AVC denials. Keep enforcing mode enabled. [Fedora policy sources](https://github.com/fedora-selinux/selinux-policy) document the standard bindings.

## Linux or macOS setup computer

Use Python 3.11+, Bash and OpenSSH. Work in the extracted bundle with your existing relay.env. For a new installation only, create a pair with `python3 pair.py "$ip"` after setting the address and save both codes privately.

```bash
read -rp "Public IPv4: " ip
read -rp "SSH username: " user
python3 -m venv .venv
.venv/bin/python -m pip install cryptography
.venv/bin/python prepare.py "$ip" --port 8443
ssh "$user@$ip" 'umask 077 && mkdir -p ~/pocketbridge-02 && chmod 700 ~/pocketbridge-02'
scp -r ready/upload "$user@$ip:pocketbridge-02/"
ssh -t "$user@$ip" 'cd ~/pocketbridge-02/upload && sudo bash install.sh'
python3 check.py
```

## Diagnosing failures

| Symptom | Action |
| --- | --- |
| Certbot error | You are running the 0.1 installer. Use `sudo bash install.sh` inside the generated upload directory. |
| VPS check passes but PC times out | Check the external zone, VPS provider and any port mapping. Confirm the correct IPv4 address. |
| PC reports a certificate error | Check the clock. Compare the server's certificate and CA with those in the same output directory. Never turn off certificate checks. |
| Android works but Lumia HTTPS fails | Check date, IP and the generated APPX. WP8.1 may reject the app's private root or the negotiated TLS suite. Record the exact Windows error only. A browser will not necessarily trust an app-specific root. |
| HTTP 401 | Check the role and that both codes came from the run that produced the installed relay.env. Do not send tokens for debugging. |
| HTTP 409 | If the server database was replaced or rolled back, verify the server's history first. To discard the previous Lumia inbox and start again, forget the relay and enter the matching code again. |
| Message authentication fails | Check that the phones have matching codes. Invalid messages block advancement of the affected page to avoid silently losing data. Recovery from mismatched content keys requires the matching original pair or starting a new stream. |
| Manual sync works but no background updates | Check **Pocket Inbox → settings** and Windows Phone background access. Automatic sync requests the modified timer. A platform registration error leaves manual sync available. |
| Android queue grows | Check the last result, network and notification access. Delivery retries through Android JobScheduler. Unselecting a source drops queued items from that app. An upload already in progress may finish. |
| No new Android posts | Check forwarding is on, the app is selected, and the system granted notification access. Ongoing, secret and group summary notifications are excluded. Android can redact sensitive content or restrict a work profile. |

## What is kept

| Place | Contents and lifetime |
| --- | --- |
| Android | Pairing and selections in app-private settings. The outbox holds up to 1,000 encrypted posts, a source package and timestamp. Entries older than 24 hours expire on queue activity. A local fingerprint cache suppresses repeated callbacks. |
| VPS | SQLite under /var/lib/pocketbridge, with encrypted message bodies, random event IDs, sequence numbers and receipt times. The relay keeps the most recent 5,000 entries for up to seven days. Expiry runs on access and periodically. Old copies can survive in server backups. |
| Lumia | App-private local storage keeps the pairing key alongside up to 200 encrypted entries. Local settings track read items, toast preference and sync status. It can display the cached entries without a network. |

Both phone codes and the app-private data are sensitive. A compromised phone or backup with the pairing key can reveal messages. Encryption conceals content from the VPS. It does not conceal traffic timing, envelope size or network addresses, or prevent the server from withholding or replaying data. The Android system listener can see notifications outside the chosen list. Filtering occurs in the sender before queuing. The relay's application has no plaintext notification logs. The VPS provider and system administrators still control host logging.

Android notification delivery, doze and network reachability can cause delays or missed events. Existing notifications are not backfilled. A one-minute requested poll period gives no end-to-end deadline. Short frequent polls can use extra power on cellular networks.

## Pause, revoke or replace

Use the Android switch to pause sending and Lumia settings to stop polling. Revoke Android notification access in the system settings to disconnect the listener. A local forget operation does not rotate tokens. To immediately disable API access on the server, run `sudo systemctl disable --now pocketbridge.service`.

For a lost device, stop the service and the pruning timer before re-pairing. Preserve the existing database directory, including any SQLite sidecar files, and the configuration in a private backup. Move the old directory and configuration aside as a unit before changing credentials so that old ciphertext does not enter a new pair. On a fresh server or a freshly provisioned instance, install a new pair from a new local directory. Retire the previous server. Never upload the old phone codes or reuse the old content key.

Stopping Pocket Inbox has no effect on the previously modified system policy. The one-minute value is system-wide. The previous Lumia Timer Trial app can restore 1800000 ms if you choose to end the experiment.
