# Pocket Bridge 0.2 • one public TCP port

Forward selected Android notifications to a Lumia 925 through your Fedora VPS. Only the HTTPS port, **8443** by default, needs to be reachable for the relay. Keep your SSH port for administration. This build uses a private TLS certificate for your IPv4 address. It never requests a public certificate, starts the default nginx site or opens TCP 80, 443 or 8008.

**Fedora 38 stopped receiving security fixes on 21 May 2024.** [Fedora's notice](https://fedoraproject.org/wiki/Design_Suite/Fedora_38) explains the risk. Use a maintained Fedora Server release before exposing the service publicly. The installer can reuse dependencies left by the earlier Certbot error. It cannot fix unsupported OS packages.

The historical installer below expects your own signed APK at apps/PocketBridge.apk. See [the current build guide](../../../BUILD-AND-TEST.md#sender-server-and-certificate-transfer). The public handoff contains Android source only.

## 1. Prepare the connection on your Windows PC

Use a private, extracted directory and Python 3.11 or newer. Copy your **existing relay.env** next to this README. Keep both original phone codes. If the old installation stopped at the Certbot version error, there is no need to uninstall anything or change Certbot.

Open PowerShell here. Enter the actual public IPv4 address without a port. Only for a brand-new pairing, run `py -3 pair.py $ip` after setting `$ip` and save the two codes privately. Generating another pair changes the phone credentials.

```powershell
$ip = Read-Host "Public IPv4 address"
$login = (Read-Host "SSH username") + "@" + $ip
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install cryptography
.\.venv\Scripts\python.exe prepare.py $ip --port 8443
```

**Set the port once with `--port 8443`.** The command puts the same IP and port in the server configuration, Android settings and Lumia package. Choose 8443 when available. Other ports must be between 1024 and 65535, except 8008, and must be allowed by SELinux for nginx. Keep the `ready` files together on the PC. Do not edit the old pairing codes to append a port.

| Generated file | Where it goes |
| --- | --- |
| `ready/upload/` | Only this directory goes to the VPS. It contains the private TLS server key, certificate, hashed credentials and service files. |
| `ready/relay.txt` | Transfer to Android and open it from Pocket Bridge. Contains only the address, port and public root certificate. |
| `ready/PocketBridge.apk` | Install on Android. |
| `ready/PocketInbox.appx` | Deploy to the Lumia. Includes your public root and endpoint. |
| `ready/ca.pem` and `ready/details.txt` | Keep on your PC for verification and the expiry date. |

The private root signing key is discarded after issuing **one certificate valid for 365 days**. The root is specific to this run. There is no automatic renewal. Keep `tls.key` private and do not send it to either phone. Keep the two phone codes, any copies of this working directory and backups private. Do not commit the generated files to Git.

## 2. Install the server

On your PC, check the SSH host key against your provider's console. These commands upload only the generated server folder. Run each command separately and stop if one fails.

```powershell
ssh $login "umask 077 && mkdir -p ~/pocketbridge-02 && chmod 700 ~/pocketbridge-02"
scp -r .\ready\upload "${login}:pocketbridge-02/"
ssh -t $login "cd ~/pocketbridge-02/upload && sudo bash install.sh"
```

When logged in as root, omit `sudo`. The installer runs nginx in its own service and leaves the default nginx configuration alone. If asked, the SELinux relay boolean lets the host's web server domain make proxy connections. It affects other processes in that domain. The installer does not disable SELinux.

When firewalld is active, match the default route's interface to the displayed zone and type **that zone name**. The installer adds only the chosen TCP port, both now and permanently. Press Enter to manage the firewall yourself. In your VPS provider's firewall, allow inbound **TCP 8443** or your chosen port. If there is a port mapping, the public number must reach the same number on this server. Keep the backend on `127.0.0.1:8008` private.

Back on the **PC**, run this external check. It uses the generated CA, verifies the IP and requests TLS 1.2. A browser can show an untrusted certificate because this is a private CA.

```powershell
py -3 check.py
```

Look for `PASS`. If it fails, see [diagnostics](docs/operations.md). Reuse the same generated files for retries. Running prepare.py again with a new output directory creates a different certificate.

## 3. Configure Android

1. Install `ready/PocketBridge.apk` and transfer **only** `ready/relay.txt` as the connection file. In Pocket Bridge, choose **Import relay.txt**. If already paired, use the import or replace action.
2. Compare the IP, port and full root SHA-256 fingerprint with `ready/details.txt` on the PC. Confirm only if they match. Enter the original **a/** code if requested. Importing a profile pauses forwarding.
3. Choose the apps to forward. Avoid banking apps, authentication apps and other private sources. Grant notification access in Android Settings, return to Pocket Bridge and turn on forwarding. Android grants broad notification access. Filtering occurs on the device.
4. Use **Send a sample** for a synthetic post if desired. The outbox holds encrypted messages and retries uploads. Android dismissals do not remove Lumia history.

## 4. Deploy the Lumia inbox

1. Deploy **ready/PocketInbox.appx** with the WP8.1 Application Deployment tool to your unlocked ARM handset. This is an unsigned development package. The private certificate is declared in the app package. No global root installation or certificate exception is requested.
2. Check the IP and port on the connect screen. Enter the original **w/** code if requested. Tap **connect and start sync**. Allow the app to run in the background. The older timer probe should remain stopped. No new registry or system DLL changes are needed.
3. The settings page displays the relay address, timer registration and last sync. This build depends on your existing one-minute timer configuration. The package's real TLS trust handling and network execution on WP8.1 still need handset verification.

## Using Pocket Inbox

- Tap an item for its full captured text and source package. Tap again to collapse. Opening it marks it read. Search works locally across app names, packages, titles and text. The **unread** view and **read all** action work offline.
- Background polling fetches up to 32 posts each time. If there is a backlog, the screen shows **more queued** and the next poll continues. The sync button requests another page.
- Each newly committed background batch can raise one toast containing only the number of new notifications. Disable it in **settings**. Manual sync adds messages without a toast.
- **Clear local inbox** keeps the sync position. **Forget relay** unregisters this app's timer and clears the local inbox and credentials. It does not revoke server access or delete Android data.


The image is a desktop rendering with simulated phone services. See [operations and recovery](docs/operations.md) for storage, privacy and troubleshooting, and [development notes](docs/development.md) for builds and verification.
