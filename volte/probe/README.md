# Lumia QMI Probe 0.6 for Windows Phone 8.1

An IMS event listener for the Lumia 925 RM-892. The [0.5 results](../analysis.md#probe-05-on-the-rm-892) showed ordinary 3GPP SMS readiness while IMS status reads still failed. The [Windows radio library tests](../analysis.md#what-windows-receives) explain why SMS registration alone cannot answer the voice question.

**Launching this build requests temporary IMSA event notifications on the app's own QMI client.** Earlier versions only sent GETs. This build does not request carrier registration, place calls, access messages, edit APNs or provision the modem. It cannot enable VoLTE. Its event subscription has been tested under ARM emulation only.

## Run

1. Keep 0.5 installed and close it. Extract the ZIP on the PC. Leave the APPX intact. Unlock the phone and connect over USB.
2. Use **Update** in the same WP8.1 tool used for 0.5. If the WP8.1 SDK is present, [update.cmd](update.cmd) calls `AppDeployCmd.exe /update`. If an update fails, keep the installed app and record the error. Use Deploy for a first installation.
3. Keep the same SIM and LTE settings. With Wi-Fi off, confirm a fresh page loads. Launch **Lumia QMI Probe** once. Leave it open until the result dialog appears so the worker can unsubscribe and release its clients. Expect a blank screen during the test. The listening window is eight seconds per accepted route, plus request and client setup time.
4. Capture the one dialog and dismiss it. No call, SMS, airplane-mode toggle, registry change or log extraction is needed.

[Version 0.5 and its original screen guide](https://github.com/marsCatXdu/lumia_stuff/tree/c0b02086660c66c1579588e0e466bee6333c5f16/volte/probe) remain available. Version 0.6 uses the same package identity and publisher.

## Read the screen

| Row | Interpretation |
|---|---|
| LTE, V/I/D | NAS 4D. LTE service, voice support, IMS voice support and reported LTE voice domain. Domain 1 means IMS, 3 means 3GPP |
| IMSA, On, Off | Transport.instance and results of requesting and withdrawing event delivery. `On OK` means the client subscription was accepted |
| Pre / Post | Registration and service GET outcomes before and after listening. R is the legacy registration bit. S is the newer registration state if present. V shows voice status and radio technology |
| Events R/S | Counts of valid registration and service events. Bad counts rejected event payloads |
| Last | The latest registration event and latest service event are separate. V always pairs status and radio technology from the same event |
| Exit / Release | Overall diagnostic exit code and last client release result. Release 0 indicates success. A release error stops the run |

`OK` is a successful QMI result, `Qn` a QMI error, `Tn` a transport error, `bad` an invalid result and `-` a skipped request. `?` means unavailable. Zero is an observed value. A quiet window can occur when the state does not change. `R1` indicates IMS registration and `V2/1` indicates full voice service on a cellular radio in the [legacy layout](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.h#L176-L224). Neither alone establishes a working LTE call.

| Exit | Meaning |
|---|---|
| 0 | IMSA opened and at least one request succeeded with no recorded open, request or release errors |
| 1 | Partial success, including NAS success with no IMSA client |
| 10 / 11 | DLL path or load error / missing export |
| 12 | No endpoints visible. Denied access can produce this result |
| 13 | Visible services, zero valid QMI replies |
| 14 | Valid QMI replies, all returned errors |
| 15 | No usable log at the end of an otherwise successful run |

## Interface and privacy

The only requests are NAS 4D for LTE context and IMSA 20/21 for registration and service status, plus IMSA 22 for [client notification settings](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.h#L237-L269). IDs are hexadecimal. The [wire definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.c#L97-L157) distinguish registration events (23) from service events (24). No IMS settings service is opened.

For each of at most two distinct routes the app requires two well-formed result fields before subscribing. A QMI error is a well-formed result. If the subscription is rejected the app skips the wait, second reads and withdrawal. If the response is malformed or times out the app attempts withdrawal. After acceptance it listens for eight seconds, repeats the GETs and withdraws. It releases each opened client before trying another transport. The two routes use separate callback storage. A missing response cannot establish whether a request took effect.

[The callback](src/events.c) keeps only numeric status, radio technology and counts. The app does not save raw QMI frames, addresses, subscriber identifiers, error text or message contents. It writes a local report and debugger output with no upload. Older reports remain untouched.

The report is named `LumiaQmiProbe-xxxxxxxx.txt` in the app's LocalState folder, with a temporary-folder fallback. Normal USB media access can hide this folder. No changes to phone access are required.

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

Only version 0.6 is packaged. The Legacy, Status and Controls targets exercise 0.3, 0.4 and 0.5. The standalone 0.6 executable is for ARM and performs the same operations.

Tests verify the package, the precise request sequence, timeout and cleanup paths, separate event contexts, rejection of malformed fields and the ARM dialog. With pinned inputs, the tests additionally execute the 925 Qualcomm receive path, the 1520 decoder, Windows radio initialization and reporting code on both platforms, and Mi 4 request builders and callbacks. The VM uses synthetic transport data throughout.
