# Reusing an old Lumia as a notification inbox

Project handoff · 1 January 2027 · Windows Phone 8.1 ARM · Lumia 925 and 1020

**Start with one synthetic notification and a manual sync.** This tests the entire message path without changing the phone's operating system. The timer experiment is optional. The separate VoLTE investigation ended without a completed call.

| Starting point | First action | Success criterion |
| --- | --- | --- |
| Working Android and relay, fresh Lumia | Keep the profile, verify its root and use the [first-install tool](timer/collector/START-HERE.txt) | A new sample appears after manual sync |
| Existing Pocket Inbox | Run the 1.19 updater with the original profile | Version 0.3.17.0 opens with the existing inbox and pairing |
| No infrastructure | Follow the [relay runbook](pocket/bridge/Guide/Operations.md) on a disposable host | HTTPS passes, Android posts a sample and the Lumia retrieves it |
| HTTPS trust warning | Follow [the trust checks below](#https-trust-on-a-second-phone) before changing anything else | The same verified endpoint passes on the PC and phone |
| Messages arrive only on opening or unlocking | Record the actual worker and timer evidence in [a locked test](#measuring-locked-operation) | Entries inside an uninterrupted locked interval, with boundary silences reported |
| Interested in VoLTE | Read the [stopped investigation](volte/history.md) | Use its offline tests and record the unresolved prerequisites |

These instructions work from a clean checkout of `main` or its extracted ZIP. The separate `history/Lumia-Source.bundle` contains the source history without packaged applications. [Build and test notes](BUILD-AND-TEST.md) describe both layouts and [the catalog](ARTIFACTS.md) maps the earlier deliveries to the reusable files. Relative links resolve from the extracted kit.

## What was demonstrated

| Platform | Evidence | Limit |
| --- | --- | --- |
| Lumia 800, WP7.8 | Earlier inspection associated a 1,800-second periodic-agent value with the ROM's BNService component. | No modified boot image was demonstrated. The WP8.1 procedure does not apply. |
| Lumia 925 RM-892 | Local toasts, a working native inbox launch, a readable system policy and a persistent change from 1,800,000 to 120,000 ms were observed. A later 60,000 ms run reportedly produced 20 starts with a longest observed gap of 60 s under mixed conditions. | Screen state and USB were not held constant in that short run. A sustained locked-phone deadline, energy cost and the final banner fix remain unverified. |
| Lumia 1020 | Reported stock policy 1,800,000 ms. Count 1 returned `0x80070057` and count 15 was accepted. Both timer originals matched the 925 backup and the third DLL matched its reference. Local reconstruction reproduced the 925 experimental pair. | The PC denied replacement of one file. An HTTPS trust warning was also reported. The final file state, successful trust installation, boot with the pair and end-to-end locked delivery were never confirmed. |
| Offline tests | Real ARM fragments or app binaries ran against controlled clocks and mocked services. Local Java, Go, Python and TLS tests crossed the sender and relay boundaries. | No emulation here models the phone's actual sleep, shell, radio or battery behavior. |

## How the project evolved

**November 2026.** The goal was to carry a Lumia as the display for notifications received elsewhere. Remote control, voice forwarding, VPN and SMS fallback were explored as ideas. The implemented path uses an Android notification listener and an HTTPS relay. There is no SMS fallback, remote Android control or requirement for a working Lumia voice call.

The initial WP7.8 route encountered a read-only signed system image. The project moved to a WP8.1 925 that could deploy development packages. The [Silverlight Minute Probe](timer/minute-probe/README.md) separates agent entry from an optional local HTTP echo. Its desktop harness is useful for testing log analysis. It uses a different application model from the WinRT timer work.

The recovered [App1 source excerpts](timer/app1/README.md) explain a misleading early observation. Version 1.0.0.9 registered both a timer and UserPresent. An unlock could cause a successful toast. The later 1.0.0.12 registrar removed the extra trigger. The later source was recovered from a saved worktree change, while the visible checkout contained the earlier registrar. The original archive also held system binaries and local build data and is excluded.

A November trace contained 15 starts. Eleven formed a five-hour sequence with ten gaps of 1,800.389–1,801.019 s, averaging 1,800.770 s. Four other entries interrupted the sequence. Lowering the accepted trigger count had left a roughly 30-minute pattern. This motivated tracing the policy service and the broker independently.

**Late December.** The recovered 925 files showed multiple generations of changes. Offline replay identified a system policy controlling regular queue visits. The phone's original value was then read as 1,800,000 ms. A 120,000 ms trial survived restart. A selected six-notice subsequence spanned 602 s, or 120.4 s per interval. The full 11-start post-reboot sample included gaps of 18–120 s. Selecting only apparently periodic entries would overstate regularity.

Timer Trace 0.1 retained registration and showed a policy stamp advance of 13 with zero recorded starts. The Battery Saver shield was visible. This left scheduler suppression, activation and logging failure unresolved. Trace 0.2 added power and access snapshots, a callback marker, write-error reporting and silent logging. The later 60-second observation justified continuing with the inbox while leaving the long locked test open.

**December to January.** Pocket Bridge 0.2 delivered a one-port relay, Android sender and JavaScript client. Pocket Inbox 0.2.1 and the desktop updater made it possible to change the phone application in place. Eighteen native releases followed. Bridge Setup 1.0 bundled the standalone relay, phone provisioning and migration. The subsequent 1020 work added a read-only collector, offline byte comparison, guided diagnostics and a certificate-transfer utility. The 1020 is a replication attempt.

## From Android to the Lumia

The Android 0.2 sender requires API 26 or later. It filters selected applications, skips its own events, ongoing notifications, group summaries and secret notifications, then queues eligible text for upload. Granting Android notification access gives the listener broad visibility. Begin with a single harmless source. Inspect the [sender](pocket/legacy/bridge-0.2/android/src/org/pocketbridge/sender/) for the filters, queue and retry logic.

| Boundary | Contract | What can go wrong |
| --- | --- | --- |
| Pairing | The `a/` and `w/` codes contain separate write and read tokens and share a content key. The profile contains the IP, port and public certificate. | A profile alone cannot recover a lost pairing code. A second Lumia using the same code can read the same inbox. |
| Upload | Android seals the event with AES-GCM and uses its random ID as associated data. It retries the same envelope. `POST /v1/events` returns 201 for a new event, 200 for an identical retry and 409 on an ID conflict. | An accepted event may still be waiting for the next phone poll. |
| Relay | The server stores credential hashes, encrypted envelopes, IDs, receipt times, stream identity and sequence numbers. Reads use `GET /v1/events?after=N` in pages of up to 32. Retention is bounded by seven days and 5,000 entries. | The server can observe traffic metadata. A new database can change stream identity. Expired entries cannot be fetched again. |
| Inbox | Manual and background work share `sync.lock`. A page must authenticate before the cursor advances. The cache holds up to 200 encrypted entries and stores the key locally. The request timeout is 11 s. | A failed transfer or authentication must leave the last good cursor intact. Protect the phone and its app data. |
| Display | Normal banners follow newly committed background messages. Manual sync, pairing and empty polls stay quiet. Tile time records the last successful sync. | A tile refresh does not establish a new message, a banner submission or a visible alert. Previews and cached tile images can expose content. |

### Fresh deployment

1. Use a maintained x86-64 Fedora host, a public IPv4 address, the Windows x64 desktop wizard and a PC with working WP8.1 SDK deployment over USB. The Lumia must already accept development APPXs. These are unsigned development tools. Verify the origin and isolate the old handset from sensitive accounts.
2. Extract `pocket/bridge/dist/PocketBridgeSetup-1.0-Public.zip` and open the enclosed EXE. On a new host select **New relay**. Use TCP 8443 if available, plus your existing SSH management route. Compare the SSH host fingerprint with the provider console before authorizing installation. Ports 80 and 443 need not be opened for this setup.
3. Save the profile and both private codes separately. Verify **Check HTTPS**. The health endpoint tests service reachability without checking message delivery. On Android keep a working sender or install [your own local APK build](BUILD-AND-TEST.md#sender-server-and-certificate-transfer), import the profile, verify the fingerprint, enter the Android code, select a source and grant notification access. Enable forwarding.
4. On the normally booted Lumia verify and install only the relay's public root as described below. For a fresh 0.3.17 install use `timer/collector/LumiaSetup.exe`, **Choose profile**, **Save phone files** and the install action. The timer buttons are independent. Use only the personalized APPX if deploying manually. The generic template is intentionally unconfigured.
5. Enter the Lumia code. Send a harmless sample from Android. Sync manually and check the text. Send a second distinct sample, sync again and verify that the first was not duplicated. Disable Start-screen previews before testing real messages.

**Existing setup.** Preserve the working phones and server. Choose **Use existing relay**, open the original `ready/relay.txt` and run **Check HTTPS**. Stop there for a connectivity check. The archived wizard includes **0.3.16**. The public wizard build omits the signed Android package and exports only the connection profile, generated public root and Lumia package. For an existing inbox run `pocket/inbox/PocketInboxUpdater-1.19.exe` against the same profile. Close the app and update in place. Avoid uninstalling it. The [release notes](pocket/inbox/README.txt) cover recovery.

**Server migration.** The 0.2 stack used Python, Gunicorn and nginx. The 1.0 service uses Go, SQLite and systemd. Snapshot the VPS first. Keep the IP, port, trust root, expiry, database and stream identity. Verify the host and health, then send a new sample and check for continuity. The [operations guide](pocket/bridge/Guide/Operations.md) covers backups and rollback. Fresh certificates have a one-year lifetime. Creation discards the root signing key. Plan a coordinated replacement before expiry. Preserve the old database and SQLite sidecars during recovery.

### HTTPS trust on a second phone

A second Lumia has its own trust store. An untrusted HTTPS certificate and a denied file replacement require separate checks. The certificate utility changes neither the scheduler nor the relay.

1. Check date, time and time zone on the phone and PC. Use a known-good original profile from the working installation. Drag it onto `pocket/certsend/LumiaCertSend.exe`. Compare the endpoint and complete SHA-256 against an independently trusted copy. On Windows use `certutil -hashfile LumiaRoot.cer SHA256`.
2. Require the tool's **PASS** for the IP, TLS 1.2 chain and `/health`. Stop if the profile, optional companion files or fingerprints disagree. An offline server can also fail this check.
3. Prefer **U** to transfer just the verified public `.cer` over USB. Installing a root changes device-wide trust. Keep the private key, codes, server configuration and PC trust store out of this operation. **W** serves only the public certificate over temporary HTTP on a trusted private LAN for up to three minutes or four downloads. Verify the entire displayed thumbprint separately before installing. Use USB if verification is unavailable.
4. In phone Internet Explorer open the actual relay HTTPS health URL. If it warns, stop and check root installation, expiry, IP and clock. If the browser passes while Pocket Inbox reports `0x80072F0D`, compare the profile used to personalize that APPX with the verified profile. Retry manual sync before testing automatic work. See [CertSend](pocket/certsend/START-HERE.txt) and [Microsoft's WinHTTP errors](https://learn.microsoft.com/en-us/windows/win32/winhttp/error-messages).

### A worker ran but no banner appeared

In 0.3.16 an absent or unreadable preference could make the UI and worker disagree. A failed shell Show call produced a similar symptom. ARM fault injection reproduced both possibilities. The handset's exact failing call remains unknown.

In 0.3.17 enable automatic sync and notification banners, then tap **test banner**. Leave the app and wait up to five minutes. The next worker can show a local test even without a new event. A real notification can replace the test. Read **Settings → sync details → Last background attempt** and **Banner**. A pending test with no attempt points first to activation. A blocked result points to notification settings. A successful submission only establishes that Windows accepted the request. The OS controls display.

If the new client cannot open, the supplied recovery updater installs 0.3.10 code under version 0.3.17.1 using the same profile. A later upgrade must exceed that version. Recovery cannot reconstruct deleted messages or keys. The app and recovery updater leave the system policy unchanged.

## Why the timer experiment has two parts

On the inspected WP8.1 binaries, the trigger and broker determine when a task becomes eligible. A separate policy cycle determines a regular opportunity to inspect that queue. Actual activation, successful HTTPS, mailbox commit and visible notification each require additional conditions. The [ARM findings](timer/analysis/FINDINGS.md) record the addresses and the [fingerprint list](timer/analysis/hashes.json) distinguishes original, earlier, snapshot and wake-experiment files.

| Question | Result on the reference build |
| --- | --- |
| Which files matched? | Both reported OS builds were 8.10.12393.890. All three inspected components were ARM32 file version 6.3.9651.0. The procedure requires exact file hashes. A version label alone is insufficient. |
| What changed? | The trigger DLL changed at eight bytes and TimeBrokerServer at eleven. Seven minimum-count checks went from 15 to 1. Four conversion constants went from 600,000,000 to 300,000,000 in 100 ns units. PSMSRV remained unchanged. [Exact offsets](timer/phone/Source/VERIFICATION.txt) are recorded. |
| What does the app request? | Pocket Inbox requests `TimeTrigger(1, false)`. In this pair, count 1 gives 30 s eligibility and count 2 gives 60 s. The UI's “one-minute” message describes registration. |
| What drives visits? | PSMSRV reads the machine-wide BackgroundModel policy, rearms a relative timer and publishes a state change. The broker's mode 1 examines queue +0x68. Mode 2 skips it. Resume can also reach mode 1. The later wake-flag experiment was excluded. |
| What is the policy range? | The captured build used a 900,000 ms default for an absent value, a special zero case and a 60,000–1,800,000 ms clamp for positive inputs. These are replay results. The recorded phone baseline was 1,800,000 ms. |
| What did replay establish? | Both counts signalled 60 times for 60 supplied one-minute visits. With visits beginning at 59.3 s and spaced 60.8 s apart, counts 1 and 2 gave 61 and 59 signals respectively. Synthetic visit times and frozen clocks cannot prove dispatch behavior in sleep. |

### Reproduce the file comparison offline

Skip this section for manual sync. Never operate on the PC's Windows directory. The helper creates files in a fresh private PC directory and does not mount, unlock or modify any phone. Keep this directory outside the extracted kit.

1. Use **Create DLL ZIP** in the collector on local copies or a verified offline phone volume. Keep the three original DLLs at the ZIP root. Keep the independent recovery backup. Never share the ZIP, registry hive or generated directories.
2. Run the commands from the kit root with Python 3.9 or later. Replace the example paths with a private archive and a new folder. Install Unicorn in a separate environment only for replay.

```powershell
py -3 timer/analysis/make_pair.py D:\Private\Lumia1020-Timers.zip D:\Private\Trial
py -3 timer/analysis/check_phone.py --dll-dir D:\Private\Trial\Replay
py -3 -m pip install unicorn==2.1.4
py -3 timer/analysis/replay.py D:\Private\Trial\Replay
```

3. Both modified outputs must match the archived 925 snapshot. The local Restore directory contains the two untouched originals. Replay also includes an unchanged PSMSRV copy. **Never install Replay.** Retained PE header checksums are stale and no new system signatures were produced. The device might fail to boot.

### Field procedure and rollback

Only attempt this on a test phone with a demonstrated offline recovery route. The [private kit procedure](timer/phone/START-HERE.txt) supplies the exact UI sequence. Place a copy of `timer/phone/Lumia1020Setup.exe` next to the locally generated Install and Restore folders. The setup tool verifies files and deploys apps. It never writes the phone's system DLLs.

- **Before booting after an interrupted copy**, verify the pair on the actual offline MainOS volume. If the pair is mixed, restore both verified originals before rebooting. If the initial hashes were unknown, stop without overwriting them. Leave PSMSRV alone.
- **Access denied** was reported on `Windows.ApplicationModel.Background.TimeBroker.dll`. Earlier 925 notes described ownership and ACL changes on individual files. An elevated backup-mode copy was later suggested for the offline 1020. Its success was never verified. Avoid recursive permission changes or guessing a drive letter. If the original pair is intact, manual sync remains available without this modification.
- **After a verified boot**, use Timer Check. It reads the policy and constructs counts 1 and 15 without registering a task. CRC labels are clues. Exact file hashes are stronger. Both counts should be accepted on the experimental pair.
- **Only for a separately confirmed original 1,800,000 ms baseline**, Timer Trial 0.2 can test 120,000 ms, restart, verify, then 60,000 ms, restart and verify again. The phone value is `HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\BackgroundModel\Policy\PolicyPeriod`, a DWORD in milliseconds. Skip writes if missing, denied, unknown or already at a different baseline. The change affects other apps, may increase battery use and survives app removal.
- **Rollback** by disabling automatic sync, restoring the recorded 1,800,000 ms in Trial when applicable, restarting and verifying. Restore both original DLLs offline and verify the pair. If normal boot is unavailable, recover both files offline first, then check the policy after boot.

## Measuring locked operation

1. Record the model, OS, hash labels, policy, app version and power state. Turn Battery Saver off. Allow the test app to run. Pause App1 and other test tools that could produce wakes. First collect a silent Timer Trace control, then test Pocket Inbox separately.
2. Unplug power and USB. Record lock and unlock from an independent clock. Leave the screen alone. Start with a short functional check. For the stock control allow at least 90 minutes. For a one-minute candidate measure at least an uninterrupted hour, then repeat overnight and compare battery drain. These are proposed tests.
3. Save the private Trace log. Count only starts inside the locked window. Report time to first entry, median, P95, maximum gap and both boundary silences, including runs with no entries. A start coincident with unlock is ambiguous. The [analysis script](timer/trace/analysis/measure.py) accepts timestamps with explicit UTC offsets.
4. In a separate run send numbered synthetic messages at varied phases. Record Android post, upload result, worker start, successful commit and visible banner. Count missing and duplicate IDs. Keep sender and receiver clocks synchronized. Report delivery latency and battery drain separately from task cadence.

```sh
python timer/trace/analysis/measure.py --log timing.log --start 2027-01-01T00:00:00Z --end 2027-01-01T01:00:00Z --target-seconds 60
```

The highest-value missing evidence is a verified 1020 file state and manual sample, followed by an uninterrupted silent locked run on each phone. Even a perfect 60 s poll cycle can exceed 60 s end to end once queuing, network and UI work are included.

## Separate VoLTE investigation

The [full history](volte/history.md), [engineering log](volte/analysis.md) and [reproduction instructions](volte/README.md) cover twelve firmware images and QMI Probe through 0.41. On the 925 the working LTE data connection was identified on 4.19. A separate IPv4 session opened on the ims APN. The modem acknowledged a direct IP voice request in 31 ms, but the receiving phone never rang. Carrier IMS registration, an accessible proxy path, voice availability and two-way audio were never established.

Version 0.40 stopped before changing IMS mode because the old value could not be verified. Version 0.41 added an optional request with uncertain persistence and no verified reversal. It has offline results only. The project stopped on 1 January 2027. No modem experiment is needed for Pocket Inbox.

## Before sharing results

Exchange only the clean ZIP or reviewed source. Record aggregate timings, test conditions, versions and error codes. Keep backups, personalized APPXs, certificate files, pairing codes, deployment folders, databases, screenshots, phone numbers, device IDs, build paths, raw logs and signing material private. The original working archives are unsuitable for redistribution. Retain third-party notices and check redistribution terms before publishing software or binaries.
