# Lumia QMI Probe 0.7 for Windows Phone 8.1

A local service inventory for the Lumia 925 RM-892. [Version 0.6](https://github.com/marsCatXdu/lumia_stuff/tree/fe84a333f312e5a08b27b667c7f7b60b98f2247b/volte/probe) received internal errors on both routes before it could listen for events. This build reads the QMUX version cache and the IPC service directory directly, including two service names used by the Mi 4 kit.

**The app only performs local lookups.** No IMS polling, subscriptions, server registration, APN changes, calls or messages. It does not enable VoLTE. The private driver interfaces have been tested in ARM emulation with the [two stock RM-892 drivers](../analysis.md#reading-service-versions-and-ipc-nodes). Physical-device behavior and access permissions are unverified.

## Run

1. Close 0.6 and leave it installed. Extract the ZIP on the PC, keeping the APPX intact. Unlock the phone and connect it over USB.
2. Select **Update** in the same WP8.1 deployment tool used for 0.6. With the WP8.1 SDK installed, [update.cmd](update.cmd) does this via AppDeployCmd. If updating fails, keep the installed version and record the error.
3. Leave the phone in its normal state with the radio on. Launch **Lumia QMI Probe** once. Capture the single dialog, including any error codes. No web page, change to Wi-Fi, call or log extraction is needed.

## Read the screen

| Column | Meaning |
|---|---|
| Service | IMS settings, IMSA registration and service status, RTP media, DCM data connection management, DSD data system determination, PDC persistent configuration, VOICE, NAS network, WMS messaging, WDS data and DMS device management |
| QMUX | Cached major.minor, in decimal. `0.0` means no nonzero version was read. `n/a` for DCM is deliberate because 0x302 is outside the one-byte QMUX service namespace |
| IPC | `N` and the first matching processor number. `+` means multiple matches. `-` means no entry returned for the requested major version. A different version or unavailable route is still possible |
| Either | `E` and a Windows error, including E5 for access denied. The app also uses E13 for malformed replies. An error leaves the value unknown |

The earlier `0.0` and `1.16` denoted transport and instance. The **QMUX** column here means a protocol version. The **IPC** column gives a processor number. None of these measures IMS registration, voice service or call success.

Exit 0 means lookups completed and three controls were visible (NAS major 1 in QMUX, IMS and IMSA in IPC). Exit 1 means a control was missing or a lookup failed. Exit 12 means no positive entry on either path. Exit 15 means the local log was unavailable after an otherwise complete run.

## Interface and privacy

[The fixed list](src/catalog.c) uses two discovery operations already present in the stock Qualcomm client. The worker opens fresh read-access handles, requests the version on QMUX link zero or up to eight IPC matches, validates the returned sizes and closes the handles. It matches the low version byte, requesting major 2 for VOICE and 1 for the other services. IPC queries keep full 32-bit IDs. The 0.7 binaries omit the QMI request and event code.

The app keeps only numeric service information, first node, counts and errors in its local log and debugger output. No ports, raw frames, network or subscriber identifiers, other app data, or uploads. Logs use `LumiaQmiProbe-xxxxxxxx.txt` under LocalState with a temporary-folder fallback. Existing reports are left untouched.

## Build and test

From the repository root on Linux with Python 3.12 and assertions enabled, run the following commands.

```bash
cd volte/probe
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python build.py
python -m unittest discover -s tests -v
```

The build uses Zig's Clang and LLD for Thumb-2. Both programs and the APPX are created in `build/`. Place `update.cmd` alongside the APPX if updating via the script. No OEM input is needed for building. For optional stock tests, use the [replay preparation step](../README.md#replay-the-arm-experiment) under `volte/` to populate `inputs/` once, then repeat the tests.

Only version 0.7 is packaged. The standalone executable also runs on ARM. Legacy, Status, Controls and Events remain regression targets for 0.3 through 0.6.

The [catalog tests](tests/test_catalog.py) check every lookup, dialog and error path including malformed, missing and inaccessible results. With the optional inputs, [driver tests](tests/test_directory.py) pass the built app's lookups through the 925's real ARM handlers using synthetic tables. Separate [server tests](tests/test_server.py) cover callback failures and donor service name registration in isolated VMs. No firmware, service code or phone log is bundled in the APPX.
