# Artifact catalog and release history

Use [the guide](Lumia-Reuse-Guide.md) to choose the experiment. Both `main` and its ZIP include the source, executable tools, two local Git bundles and checksums. The source-only project history is in `history/Lumia-Source.bundle`. Keep installed phone profiles and original OS images private.

## What to open

| Earlier delivery or experiment | Where it is preserved | Use and status |
| --- | --- | --- |
| WP7.8 Lumia 800 | [Historical note](Lumia-Reuse-Guide.md#how-the-project-evolved) | Separate ROM experiment. No deployable image. |
| WP81-Linux-Lab.tar.gz and WP81-Lab-Results.html | [Linux rebuild and archive recovery](emulation/wp81/), [scripts](emulation/wp81/linux/), [offline report](emulation/wp81/WP81-Lab-Results.html) | QEMU for ARM32, pinned build inputs, guest controls, disk tests and evidence for the 820, 925 and 1020. The rebuild script joins and verifies all eight parts. Guest firmware and personal state are excluded. |
| Lumia925Sync, MinuteProbe.xap | [timer/minute-probe](timer/minute-probe/README.md) | Silverlight agent, echo server, analyzer and SDK build notes. ZIP adds the sample XAP. |
| App1 versions 1.0.0.9 and 1.0.0.12 | [timer/app1](timer/app1/README.md) | Recovered C# trigger and worker classes only. Use them to compare unlock and timer behavior. |
| Lumia925 Timer Analysis | [timer/analysis](timer/analysis/FINDINGS.md) | Fingerprints, private local checker, ARM replay and local pair generator. The replay omits the real historical timing fixture. |
| Policy Reader and measurement branch | [timer](timer/README.md) | Example registry setting is fictitious. The stand-alone Timer Check app knows the actual policy location. |
| Timer Trace 0.1 → 0.2 | [timer/trace](timer/trace/README.md) | ZIP adds LumiaTimerTrace.appx 0.2. The original 0.1 result is in the history. No phone logs are included. |
| Timer Check 1.0 and Timer Trial 0.2 | [timer/phone](timer/phone/START-HERE.txt) | ZIP adds the two APPXs under Tools. Check reads and constructs triggers. Trial can persistently change the system policy. |
| Pocket Bridge 0.2 | [pocket/legacy/bridge-0.2](pocket/legacy/bridge-0.2/docs/development.md) | Android sender source, pairing tools, first relay, WP JavaScript client and protocol tests. Build the Android sender locally with your own signing key. |
| Pocket Inbox 0.2.1, PC updater 1.1 | [inbox-0.2.1](pocket/legacy/inbox-0.2.1/) and [updater-1.1](pocket/legacy/updater-1.1/) | Earlier local inbox, protocol fixtures and desktop source. Kept for migration tests. |
| Native Pocket Inbox | [pocket/inbox](pocket/inbox/BUILD.md) | Current C++/XAML app, Sync.dll and TileInk.dll source, tests and 1.19 updater. ZIP adds generic package and recovery resources. |
| PocketBridge-Setup-1.0.zip | [pocket/bridge](pocket/bridge/Guide/Operations.md) | ZIP adds dist/PocketBridgeSetup-1.0-Public.zip with Go service, setup helper and Inbox 0.3.16. This public rebuild omits the original signed Android APK. |
| PocketInbox-Lumia1020-0.3.17.zip | [timer/collector](timer/collector/START-HERE.txt) | ZIP adds LumiaSetup.exe. Fresh personalized 0.3.17 install, read-only diagnostic and original DLL collection. |
| Lumia1020-Timers-PocketInbox-0.3.17.zip | [timer/phone](timer/phone/Source/VERIFICATION.txt) | ZIP adds Lumia1020Setup.exe. Its original Install and Restore folders are excluded. Generate them locally using matching private inputs. |
| LumiaTrust.py and LumiaCertSend.py | [legacy certificate utilities](pocket/legacy/certificates/) | Earlier Python tools for a complete 0.2 ready directory. Use the newer utility for a profile alone. |
| LumiaCertSend-1.0-Windows-x64.zip | [pocket/certsend](pocket/certsend/START-HERE.txt) | ZIP adds LumiaCertSend.exe. Checks the profile and live TLS, then offers transfer of the public certificate only. |
| Lumia QMI Probe through 0.41 | [volte](volte/README.md) | Source, offline tests, results tables, full technical history and firmware references. Project stopped. No firmware, probe binary or operational voice solution included. |

## Pocket Inbox progression

The [18-row release index](pocket/releases.csv) records the names, lengths and SHA-256 digests of the **original generic release ZIPs** and their APPX templates. Those digests identify previous deliveries. Use SHA256SUMS.txt for the extracted handoff. The historical Git bundle preserves each release's source, tests, build notes and available updater and recovery source. Its dates are synthetic ordering markers. The tags are release labels, not original development commits.

| Client | PC updater | Main change |
| --- | --- | --- |
| 0.3.0 | 1.2 | Native ARM C++ and XAML client replaced the JavaScript foreground. Retained the mailbox and pairing contract. |
| 0.3.1 | 1.3 | Startup changes and fault reporting after early launch failures. |
| 0.3.2 | 1.4 | Kept a single window root and deferred list population. A 925 launch was confirmed. |
| 0.3.3 | 1.5 | Status-bar clearance, stretched rows, aligned timestamps and compact controls. |
| 0.3.4 | 1.6 | Forward and reverse page turns, preserving the calling search or application list. |
| 0.3.5 | 1.7 | Reversed the turn direction and extended transition times. |
| 0.3.6 | 1.8 | Last-success time in the title and a collapsible status footer. |
| 0.3.7 | 1.9 | Right-aligned title time with fallback behavior on layout failure. |
| 0.3.8 | 1.10 | Faster transitions, prepared pages, retained lists and delayed work during animation. |
| 0.3.9 | 1.11 | Start tile, unread count, previews and last-sync status. |
| 0.3.10 | 1.12 | Transparent theme-aware tile. Later chosen as the recovery code base. |
| 0.3.11 | 1.13 | Image tiles, several sizes and local PNG rotation. A renderer fault prompted the next fix. |
| 0.3.12 | 1.14 | Corrected DirectWrite interface slots and protected the foreground and worker from a repeated failed draw. |
| 0.3.13 | 1.15 | Packaged glyphs for a local rendering path. Font notices are preserved. |
| 0.3.14 | 1.16 | Sharper size targets, per-field font fallback and clock normalization. |
| 0.3.15 | 1.17 | Exclusive interruption marker and more precise renderer errors after guard failures. |
| 0.3.16 | 1.18 | User choice of Segoe WP or local tile font. This is the version inside Setup 1.0. |
| 0.3.17 | 1.19 | Shared banner preference handling, policy and submission errors, one-shot worker test. Final handset confirmation is pending. |

## Retrieve a previous revision offline

From the extracted ZIP root, clone the local bundles to **new** folders. Neither clone depends on a server. The source history is a privacy-edited derivative. It retains the two original development lines and adds the handoff on main. Commit IDs differ from the public project. Some historical source links now target the current local file. For historical semantics inspect the corresponding source revision.

```sh
git clone history/Lumia-Source.bundle local-lumia
git -C local-lumia log --all --oneline
git clone history/Inbox-Versions.bundle old-inbox
git -C old-inbox tag --list
git -C old-inbox switch --detach inbox-0.3.16
git -C old-inbox diff inbox-0.3.16 inbox-0.3.17 -- source/src
```

The first bundle contains project source and docs. The second holds 18 release snapshots under source/. No application, server or phone needs to be installed to compare the code. Old release notes refer to their original ZIP layouts. The current [build notes](BUILD-AND-TEST.md) take precedence.
