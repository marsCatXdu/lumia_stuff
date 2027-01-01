# Pocket Bridge 1.0

Extract the public wizard ZIP inside pocket/bridge/dist and run its EXE as your normal Windows user. The recommended desktop is x64 Windows 10 or 11 with .NET Framework 4.8. The EXE contains the SSH client, Linux binary and Lumia APPX template. The public wizard excludes the signed Android package. Keep an existing sender or [build it locally](../../../BUILD-AND-TEST.md#sender-server-and-certificate-transfer). No separate Python, nginx, Certbot, domain, Windows OpenSSH installation or public admin panel is required. The build is unsigned. Verify the origin before entering credentials.

## Choose a profile


| Current situation | Action |
| --- | --- |
| Both phones work | Choose **Use existing relay** and open your original **ready\relay.txt**. You can stop after **Check HTTPS**. |
| Replace the 0.2 server on the same VPS | Use the original profile, take a VPS snapshot, then choose **SSH setup**. Keep the current IP and port. Leave both phones installed. |
| Set up a new pair on an empty server | Choose **New relay**, enter the public IPv4 address and select a port from 1024 to 65535 excluding 8008. Create the profile only once. |
| Retry after connectivity trouble | Reopen the same saved profile on the same Windows account. Fix the failed step and run **Check HTTPS** or **SSH setup** again. |
| Transfer files with your own client | Click **Save Linux kit**. Follow the manual transfer instructions below. |

The wizard remembers the last opened public profile. It also looks beside the EXE and in a nearby ready folder. Always check the displayed address before proceeding. A public profile contains the IP, port and public root. It cannot restore lost phone codes or create the original identity on an empty VPS.

## Connect and deploy

Use a standard x86-64 Fedora Server installation with systemd, Bash, core utilities, useradd and an SSH server. The automatic zone selection uses iproute. Use a supported release. [Fedora 38 stopped receiving security updates on 21 May 2024](https://discussion.fedoraproject.org/t/f38-is-end-of-life/117727). This wizard does not update Fedora. It leaves SELinux enabled.

1. Allow the relay's chosen inbound TCP port at your VPS provider. Keep SSH separately available. The public port must map to the same number on the server. The relay listens on all IPv4 interfaces. The installer does not need 80, 443 or an exposed backend port.
2. Enter the SSH user and port. Use a password **or** select an OpenSSH private key and, if encrypted, its passphrase. For an administrative user, enter a sudo password if needed. Leave the field blank for passwordless sudo. SSH agent, interactive MFA, jump hosts and terminal-only sudo policies require manual transfer.
3. On a new installation, **Allow TCP in firewalld** defaults to on. Auto uses the default route's interface and its zone. Choose an explicit external zone for a multi-interface host. The wizard never manages the provider's firewall. On a working relay the default is to keep existing rules.
4. Click **Verify host**. Obtain the SSH server key from an independently trusted provider console. The following command displays the standard public host keys there.

       for f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf "$f"; done

   Compare the full SHA256 fingerprint with one of the keys shown. Choose **No** if you cannot verify a match. **Yes** starts installation. The verified key is checked again before login. No SSH password or private SSH key is saved in the profile.
5. Wait for **Check HTTPS**. The PC uses the profile root and IP, forces TLS 1.2, rejects redirects and checks the public health response. A normal browser may not trust this private root. No PC-wide trust change is needed. The check covers transport and service health. On a 0.2 server it does not verify database health. Use the Android sample and a Lumia sync to verify the phone codes and end-to-end delivery.

## Phone setup

**Working phones can skip this section.** For a new profile, open **Phone files**. Back up the two codes from **Pairing codes** in a password manager. Each contains a shared message key. The Android code starts with a/ and the Lumia code starts with w/. Keep them off the VPS. The button is available only if this Windows account has the original encrypted setup.

- **Android** — Install your locally built PocketBridge.apk, transfer relay.txt, and use **Import relay.txt**. Compare the IP, port and SHA-256 fingerprint with the wizard. Enter the Android code, choose which apps to forward, grant notification access, turn on forwarding and send a sample. Android grants broad notification access. Select sources carefully.
- **Lumia 925** — Verify LumiaRoot.cer before installing it. On your trusted PC in the Phone files directory, run the command below and compare the entire hash with the wizard. Transfer that exact file directly over USB. Open the .cer file on the phone and approve only your verified root. Installing this root changes the phone's system trust. Keep the Windows trust store unchanged.

      certutil -hashfile LumiaRoot.cer SHA256

  Close Pocket Inbox, connect the unlocked WP8.1 ARM phone over USB and click **USB deploy**. Select **Yes** for an in-place update or **No** only for a first install. The wizard locates the WP8.1 SDK deployment tool or prompts for AppDeployCmd.exe. Use the personalized APPX from **Open files** for manual deployment. On first launch, enter the Lumia code and allow background access. Your existing one-minute OS timer configuration is still required. The wizard makes no registry or OS DLL changes.

**Local storage.** The wizard saves profiles in %LOCALAPPDATA%\PocketBridge\Setups under the root fingerprint. The public build exports the Lumia app, the public certificate and relay.txt. A newly created profile also has Pairing.dpapi outside this directory. Windows protects the server configuration and codes there for the current account. Copying the encrypted file to a new computer is not a recovery plan. Save the codes separately, protect your backups, and keep the original 0.2 files. Authentication tokens and the shared message key are excluded from the server configuration.

## Manual transfer

Use this option if you prefer SSH through your own client. **Save Linux kit** writes an unencrypted tar.gz archive. With a new pairing, it contains a private TLS key and the hashed credentials. With an imported public profile alone, it can only upgrade the matching existing server. Keep all server kits outside phone folders, cloud sync and source control. Do not send one to either phone.

In a new private directory on the VPS, upload the kit using your trusted client. Use its actual file name. For a working relay, keep the existing firewall rules.

    umask 077
    tar -xzf PocketBridge-Linux.tar.gz
    sudo ./pocketbridge install setup.input skip

On a new server replace **skip** with **auto** to configure firewalld, or supply an explicit zone name. The Linux app embeds the installer and systemd unit. Use an executable filesystem for staging. The installed service runs from /opt/pocketbridge. After successful installation, remove unnecessary staging copies of the kit and setup.input. Return to **Check HTTPS** on the PC.

## What changes on the VPS

The installer verifies the existing identity before switching. An unknown service, different IP, port or root, or missing existing database blocks a normal upgrade. There is a short service interruption during the database backup and switch. The 0.2 migration recognizes the original dedicated nginx listener, Gunicorn service and cleanup timer. A manually modified deployment may need individual review.

| Location | Contents |
| --- | --- |
| /opt/pocketbridge/pocketbridge | Standalone Linux x86-64 application with HTTPS and SQLite |
| /etc/systemd/system/pocketbridge.service | Unit starting on boot as the pocketbridge account |
| /etc/pocketbridge/server.json | Root-only TLS key, certificate, public profile and credential hashes |
| /var/lib/pocketbridge/inbox.sqlite | Existing encrypted notifications and sequence state |
| /var/backups/pocketbridge/setup-* | Per-installation snapshots of previous files and database when present |

The service reads its configuration through systemd LoadCredential. It keeps up to 5,000 encrypted messages for up to seven days, with cleanup during normal activity and hourly while idle. Backups can retain old ciphertext and secrets longer. Restrict access and remove obsolete backups after verification. The service exposes only the health and event endpoints. It has no web management interface.

## Recovery and diagnostics

Use **View log** after deployment or a failed public check. The installer stops the old dedicated listener for handoff and disables it and the old timer only after a local health check. A failed local check during an upgrade triggers an attempt to restore the previous service. A successful local check followed by a public network failure leaves the new server running. Check the provider firewall, firewalld zone, TCP mapping, server time and original profile. A lost SSH connection may leave staging files or an incomplete switch. Inspect the service first.

    sudo systemctl status pocketbridge --no-pager
    sudo journalctl -u pocketbridge -n 60 --no-pager
    sudo /opt/pocketbridge/pocketbridge check
    sudo firewall-cmd --get-active-zones

For a first install whose local check failed, use the same saved pairing to retry after addressing the failure. For an interrupted migration, inspect the backup path printed in the log. Keep the current database if it is healthy. The 0.2 and 1.0 services use the same schema. Do not put an older database back over new notifications. Do not start both HTTPS listeners together.

### Revert a successful 0.2 migration

Only use this on the original 0.2 host if the old packages, nginx configuration and service files are still present. Take a snapshot first. In a root shell, substitute the actual backup path whose mode file reads **migrate**. The commands below retain the current inbox and move the newer configuration into a separate root-only folder.

    (
      set -eu
      save=/var/backups/pocketbridge/setup-XXXXXXXX
      test "$(cat "$save/mode")" = migrate
      test -f "$save/pocketbridge.service"
      test -f /etc/nginx/pocketbridge-private.conf
      test -f /opt/pocketbridge/relay.py
      /usr/sbin/nginx -t -c /etc/nginx/pocketbridge-private.conf
      hold=$(mktemp -d /var/backups/pocketbridge/standalone-XXXXXXXX)
      systemctl stop pocketbridge.service
      mv /etc/pocketbridge/server.json "$hold/"
      mv /opt/pocketbridge/pocketbridge "$hold/"
      install -m 0644 "$save/pocketbridge.service" /etc/systemd/system/pocketbridge.service
      restorecon /etc/systemd/system/pocketbridge.service
      systemctl daemon-reload
      systemctl enable --now pocketbridge.service pocketbridge-https.service pocketbridge-prune.timer
    )

Check public HTTPS and send a sample after recovery. Restoring an older VPS snapshot may reset the server cursor and lose messages received after the snapshot.

## Certificate lifetime

New HTTPS certificates last one year. **Check HTTPS** shows the expiry in UTC. An upgrade retains the existing certificate and expiry. The private root signing key is discarded at creation, so renewal is not automatic. Plan replacement before expiry. This version does not rotate trust or change the existing port in place. A replacement on a clean host requires a new profile and both phones must receive the new trust material and codes. Keep your existing setup available until the replacement works.
