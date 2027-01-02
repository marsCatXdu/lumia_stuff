# Building and checking the handoff

Read [the deployment guide](Lumia-Reuse-Guide.md) before using a handset. Build from a disposable working copy. Keep any real device inputs, relay profiles, local signing stores and test output outside version control. Use a separate Python environment for each Zig version. The older timer programs and the newest client pin different releases.

## Test record for this handoff

| Area | Checked here | Still needs external equipment |
| --- | --- | --- |
| [WP8.1 QEMU lab](emulation/wp81/) | Tested virtual display, input, ARM execution, disk isolation and the recorded DLL comparisons. The rebuild uses a new directory outside the checkout. | Private guest inputs for a new boot. A phone for standby, radio, hardware button and battery tests. |
| Policy Reader, Timer Check | Built in isolation and ran 7 and 4 tests respectively. Timer Check matched the delivered package byte for byte. | Actual registry access and constructor results on a given build. |
| Timer Trace 0.2, Trial 0.2 | Ran 13 and 7 ARM tests against the released APPXs and their extracted payloads. | Real background activation, policy persistence and idle behavior. |
| Local pair helper | Matched the original and experimental pairs byte for byte. Refused an existing output folder and seven invalid input cases. Replayed both counts with mock clocks. | Bootability and the phone's actual loaded binaries. |
| Pocket Inbox 0.3.17 | Rebuilt the identical generic APPX, checked the package, generated disposable sender fixtures and ran the ARM UI, worker, tile and banner tests. | Windows USB deployment, actual text rendering and shell banner visibility. |
| Bridge 1.0 | Built the server and helper. Go tests, installer fixtures, Java and legacy 0.2 interoperation, TLS, restart, migration and rollback checks passed locally. The public wizard passed a Mono screen and export test with a synthetic profile. Its phone export contained three files and no APK. | A maintained Fedora host with real firewall and service management, and both phones. |
| CertSend 1.0 | Local TLS and transfer tests with disposable certificates passed. Rebuilt Windows x64 EXE matched the delivered file. | Actual connection and phone root installation. |
| VoLTE 0.41 | Preserved the prior project record of 488 offline tests across 70 modules. This handoff did not rerun the original firmware experiments. | No handset result for 0.41. Treat the investigation as closed. |

The handoff used the available Zig 0.14.1 toolchain for the reader smoke build. Its archived recipe pins 0.13.0. Prefer the pinned environment for reproducing the older packages. Tests of mock WinRT services do not validate sleep or deployment.

## Native client

Use Python 3.11 or later and a JDK. From the kit root in a POSIX shell, create a fresh environment, then run the following. Test data in the temporary folder is disposable. In PowerShell, preserve UTF-8 when redirecting the JSON.

```sh
cd pocket/inbox
python -m pip install ziglang==0.14.1 pefile==2024.8.26 unicorn==2.1.4 cryptography "Pillow>=10.1"
python build.py
python tests/package.py
scratch=$(mktemp -d)
python tests/fixtures.py ../legacy/inbox-0.2.1 > "$scratch/fixtures.json"
python tests/arm.py "$scratch/fixtures.json"
```

The build regenerates the generic APPX and updates its digest in updater/Package.cs. The archive includes the required glyph data and [font notices](pocket/inbox/src/TileFont-Licenses.txt). Run updater/Build.cmd on Windows with the .NET Framework compiler. The [native notes](pocket/inbox/BUILD.md) explain ABI layout, tile tests, startup fallback and deployment. Never publish a personalized APPX.

## Sender, server and certificate transfer

Android source is in [the 0.2 tree](pocket/legacy/bridge-0.2/android/). From that directory run `python build.py` with JDK 17 or 21 and Android SDK platform 35 plus build-tools 35.0.0. The output is build/PocketBridge.apk. The default key store lives under the local home directory in .pocketbridge. Keep the signing material private. A new signing key cannot update an APK signed by another key in place. Back up the original codes before switching installations.

From the kit root on x86-64 Linux use Go 1.27.5, GCC with static libc, Bash, gzip, Python with cryptography and a JDK. The first build needs the pinned Go modules. Use an isolated machine for interoperation tests because a temporary listener may bind to all IPv4 interfaces. The optional old setup test uses the APK in the original apps directory. For that optional test create the apps folder and copy your locally built APK to `pocket/legacy/bridge-0.2/apps/PocketBridge.apk`.

```sh
cd pocket/bridge
bash build.sh
python3 tests/installer.py
python3 tests/interop.py
python3 tests/old_setup.py ../legacy/bridge-0.2
cd ../certsend/Source
go test -buildvcs=false ./...
GOOS=windows GOARCH=amd64 CGO_ENABLED=0 go build -buildvcs=false -trimpath -ldflags="-s -w" -o ../LumiaCertSend-rebuilt.exe .
```

The optional CertSend compatibility test skips unless supplied with a disposable legacy fixture. For the desktop wizard, use the [build notes](pocket/bridge/BUILD.md). The public build embeds BridgeWorker.exe and the generic 0.3.16 APPX. The original APK and the wizard that embedded it are excluded to keep signing certificates out of the distribution. Reconstruct the older client from the [release bundle](ARTIFACTS.md#retrieve-a-previous-revision-offline) or use the exact generic input in the ZIP. A rebuilt resource must match the expected digest before embedding. Resolve source or toolchain differences before updating any reference hash.

## Timer and phone tools

From each of the following source folders, run the commands in its own environment. The Policy Reader example points to a synthetic setting. Use Timer Check for the fixed project diagnostic. Trial is a separate, state-changing program.

| Working directory | Zig pin | Result |
| --- | --- | --- |
| timer | 0.13.0 | Policy Reader |
| timer/trace | 0.13.0 | Silent Timer Trace |
| timer/phone/Source/Check | 0.14.1 | Read-only Timer Check |
| timer/phone/Source/Trial | 0.13.0 | Timer Trial |

```sh
python -m pip install -r requirements.txt
python probe/build.py
python -m unittest discover -s tests -v
```

The Windows desktop programs use .NET Framework C# 5. The handoff ZIP already places the original generic resources at the paths expected by both Build.cmd files. From a source-only checkout place the 0.3.17 generic APPX in each Source/desktop directory, Timer Check in timer/collector, and both diagnostic APPXs in timer/phone/Tools. The collector reuses the Timer Check source under timer/phone/Source/Check. Read [the collector notes](timer/collector/BUILD.txt) and [the phone verification record](timer/phone/Source/VERIFICATION.txt).

For the local file generator run `python timer/analysis/test_pair.py /path/to/private/original.zip`. It checks round trips, mixed pairs, duplicates, truncation, an unknown input, a changed policy DLL, unexpected entries, missing files and overwrite refusal. Only original matching files work. Use the [guide](Lumia-Reuse-Guide.md#reproduce-the-file-comparison-offline) for the independent replay.

## Archive integrity

Extract to a short local path. Before running binaries, verify the ZIP digest supplied separately if available. From the extracted root, `sha256sum -c SHA256SUMS.txt` verifies every payload file with the archived line endings. For a cross-platform check run `python verify_kit.py`. A checksum stored with the files can detect accidental changes. Independently verify the origin of the package before trusting it with credentials.

Historical code and third-party components retain their own notices. No new blanket redistribution license has been added.
