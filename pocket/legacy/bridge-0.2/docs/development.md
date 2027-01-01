# Implementation and builds

## Data flow

The Android notification listener selects new text notifications, records app label and package, title, text and post time, and skips ongoing notifications, group summaries, secret notifications and its own app. A title is limited to 200 UTF-16 units and body to 1,200 plus a possible ellipsis. For long JSON encodings the body is further reduced. Some apps expose only summary text. Android may conceal sensitive fields. See the [listener API](https://developer.android.com/reference/android/service/notification/NotificationListenerService) and [Android 15 privacy changes](https://developer.android.com/about/versions/15/behavior-changes-all).

A single local pairing operation creates two independent 128-bit bearer tokens and a separate 128-bit content key. A trailing CRC32 detects transcription mistakes. Authentication uses the bearer tokens over HTTPS. The VPS stores only SHA-256 hashes of tokens. The Android client uses the platform AES-GCM implementation with a random 12-byte nonce per event, 128-bit tag and the random 32-character event ID as UTF-8 associated data. The same sealed envelope is reused during retries. The Lumia authenticates and decodes messages using the AES, GCM, bit array and codec modules of SJCL 1.0.9 under the included BSD license. The raw content key never appears in requests.

| Route | Credential | Behavior |
| --- | --- | --- |
| GET /health | None | Service liveness |
| POST /v1/events | Android | Body has id and box. The latter encodes nonce, ciphertext and tag in base64. 201 for a new sequence, 200 for an identical retry and 409 for a conflicting ID. |
| GET /v1/events?after=N | Lumia | Up to 32 rows in ascending server sequence order, stream identity, retention floor and a more flag. No server-side read acknowledgement. |

Pocket Inbox is a local [Windows Phone 8.1 HTML/JavaScript app](https://devblogs.microsoft.com/visualstudio/building-windows-phone-8-1-apps-in-html/). It uses ES5, WinRT HTTP and local file storage, and a packaged JavaScript background worker. It has no remote scripts. Its manifest and registration both reference worker.js. The sole trigger is TimeTrigger(1, false), matching the request made by the earlier native timer probe. This relies on the user's configured Lumia. The capture interval cannot be assumed on stock phones.

Foreground and background sync share an exclusive file handle, disabled redirects, an 11-second request timer, and the same page processor. Only an authenticated page with contiguous sequence numbers can advance the cursor, except for explicitly expired rows. Messages and cursor are written as one snapshot via temporary file replacement. A failed commit leaves the previous position for retry. Empty polls normally write only a small status setting. Read flags are local. Toast creation follows a successful commit. Manual refresh does not produce a toast.

## Rebuild

Run in the top-level directory with Python 3.11 or later. Build the Android sender locally, create the apps directory and copy your APK into it before running the legacy generator. Rebuilds go into the respective build folders. For a private connection use prepare.py, which creates the actual Lumia APPX with the correct IP, port and root certificate. The generic WP build below is for workstation tests only.

```bash
python3 wp/build.py
python3 android/build.py
```

The APPX builder uses only Python's standard library. Windows Phone development deployment is required. Its ARM package contains a local HTML interface, scripts and image assets. There is no replacement system DLL.

The Android build needs JDK 17 or 21, Android SDK Platform 35 and Build Tools 35.0.0. Set ANDROID_HOME or set ANDROID_JAR and BUILD_TOOLS directly. The build uses aapt2, javac, D8, zipalign and apksigner. The APK targets API 35, minimum API 26. A local signing key and password are created under ~/.pocketbridge on first build. Keep them private and back them up to sign your own future builds. The distributed development APK uses a separate signing key that is excluded from this archive. Switching signers requires uninstalling the existing APK and re-pairing. Save your phone code first.

## Verification

The following commands need Python with cryptography, Node.js and the JDK. Build the APPX before running tests from source.

```bash
python3 -m unittest discover -s tests -v
python3 tests/interop.py
```

The optional Linux test requires nginx on PATH, a JDK, Node.js and Gunicorn installed in the active Python environment. It uses temporary ports and the real private provisioning code. The certificate subject is a synthetic test address. All test connections go to loopback.

```bash
python3 tests/tls_loopback.py
```

Optional browser preview with Python Playwright and CHROMIUM set to a Chromium executable.

```bash
python3 tests/test_ui.py
```

## 0.2 deployment and verification

The private mode replaces the 0.1.1 public certificate installer. It keeps the previous wire format and the relay database schema. The setup computer builds a dedicated APPX with a package certificate declaration, ExclusiveTrust, one public CA certificate and a fixed IPv4 endpoint. Android imports the same public root and endpoint through the document picker. Its per-connection TLS context uses the platform trust manager and hostname verifier. Redirects are disabled. Neither phone requires an OS-wide CA install. Keep any device policy restrictions in place.

The provisioning script signs a server certificate with one IP subject alternative name. Only the resulting server private key is copied to the VPS. The CA key never leaves the setup process. Reissuing changes both phones' trust profiles. The certificate does not include a port. The port is configured separately by prepare.py in the nginx template input, Android settings and Lumia package. The previous [public IP certificate flow](https://letsencrypt.org/docs/challenge-types/) cannot use 8443 to satisfy its public HTTP validation challenge.

Package checks included APK v2/v3 signature and alignment, APPX block hashes, ES5 parsing, an IP and trust mismatch test, a TLS 1.2 loopback run with 35 encrypted messages on two pages, and a simulated UI exercise. The private test uses the actual Java certificate loader and encryption code. A desktop Java TLS socket tests the trust context while a local client transports the encrypted pages. Node runs the packaged worker with mock WinRT APIs. The UI test accepts a custom TEST_APPX path for a test subject of 8.8.8.8, with all network calls simulated.

A rootless Fedora 44 test used nginx 1.30.9, Gunicorn 23, Python 3.14 and port 8443. systemd-analyze checked the unit files. The test harness provided service startup, an alternate nginx worker identity, loopback binding and simulated account, SELinux and firewall operations. It confirmed that the installer skipped DNF with the required packages present. Fedora 38 itself, an enforcing host, on-device certificate trust and real phone background operation remain unverified.
