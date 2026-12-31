# Lumia QMI Probe 0.4 for Windows Phone 8.1

A single-screen diagnostic for the Lumia 925 RM-892. The stock 925 Windows radio library uses the Wireless Messaging Service (WMS) to check IMS messaging status. [The offline experiment](../analysis.md#the-925-ims-status-command) reproduces that path. Version 0.4 reads the WMS fields alongside IMSA registration and voice availability.

The [previous test](../analysis.md#probe-03-voice-and-data-controls) isolated a voice selector that failed in both requests containing it. Mobile data worked while the probe's WDS client showed no active connection. This version also checks network attachment independently of that client.

## Run

1. Keep version 0.3 installed. Close the app, connect the phone over USB and unlock the screen. Extract the ZIP. Leave the APPX intact.
2. Run [update.cmd](update.cmd) next to `LumiaQmiProbe.appx`, or select **Update** in the WP8.1 deployment tool. The script only calls the WP8.1 SDK's `AppDeployCmd.exe /update`. If it fails, retain the installed version and record the error. For a first installation, use your existing WP8.1 deployment tool in Deploy mode.
3. Keep the same SIM and, if possible, the same working LTE data connection with Wi-Fi off. Launch **Lumia QMI Probe**. Wait for one dialog and capture it. Dismiss to exit. The screen can be blank during requests. Each request has a two-second timeout plus client setup and release time.

The ARM package is an unsigned development build. Its product identity and publisher match 0.3. The VM checks the code paths and packaging. Deployment and live 0.4 results remain untested.

## Read the screen

`OK` means a successful result, `Qn` a QMI error, `Tn` a transport error, `bad` an invalid result and `-` a skipped request. A missing or unusable field shows `?`. A zero is a returned value. The table uses hexadecimal message IDs and decimal values.

| Row | Source and interpretation |
|---|---|
| LTE, V/I/D, SMS | NAS 4D. LTE service 2 means available. Voice support, IMS voice support, LTE voice domain and SMS domain follow. Domain 1 means IMS and 3 means 3GPP |
| NAS, Net | Outcomes for 4D and 24. Network registration 1 means registered |
| CS/PS, WDS | Circuit and packet attachment from NAS 24. Each is 0 unknown, 1 attached, 2 detached. WDS outcomes are 22 and 85 |
| Link, Attach=ims | WDS 22 on this client (1 disconnected, 2 connected). WDS 85 exact case-insensitive match of the LTE attach APN to `ims`. A separate IMS connection may exist |
| IP, OTA | WDS 85 IP support type 0 IPv4, 1 IPv6, 2 both. Over-the-air attach flag 0 no, 1 yes |
| WMS | Transport.instance followed by outcomes for transport information 48, network registration 4A and domain preference 51 |
| SMS reg, Type/cap | WMS 48 registration flag (0 no, 1 yes), transport type (0 IMS) and format capability (0 CDMA, 1 GW) |
| WMS net, LTE pref | WMS 4A status (0 no service, 1 in progress, 2 failed, 3 limited, 4 full). WMS 51 LTE SMS preference (0 none, 1 IMS) |
| IMSA | Transport.instance followed by registration 20 and service status 21 |
| Reg or State, Voice | Legacy registration flag or newer state when supplied. IMSA voice service status and radio access technology are shown separately |
| GETs, Exit | Successes divided by valid QMI results. Errors count as replies. At most nine requests |

**SMS reg 1 with Type 0 indicates IMS messaging registration.** This cannot establish voice registration, audio or a completed LTE call. If Type is missing, reporting the registration bit alone as IMS would be ambiguous. The app preserves the original optional fields. A failed IMSA call leaves the voice fields unknown.

| Exit | Meaning |
|---|---|
| 0 | Some successful GETs and no recorded open, query or release failures. A service may still be absent |
| 1 | Partial success |
| 10 / 11 | DLL path or load error / missing export |
| 12 | No endpoints visible. Denied access can produce this result |
| 13 | Visible services, zero valid QMI replies |
| 14 | Valid QMI replies, all returned errors |
| 15 | No usable log at the end of an otherwise successful run |

## Interface and privacy

The fixed allowlist uses NAS (03/1), WDS (01/1), IMSA (21/1) and WMS (05/1), given as service ID / protocol major. The first listed route that opens is used once per service. No additional transport is tried after a successful open. All nine GETs have empty bodies. Release failure stops the run.

The probe never reads SMS contents, initiates registration, starts a data session, dials, edits profiles or writes modem configuration. It outputs selected numbers only, without APN strings, IP addresses, raw frames, subscriber or cell identifiers. It writes a new app-local report and debugger output, with no upload. Earlier reports are left alone. The screenshot is sufficient.

The report is named `LumiaQmiProbe-xxxxxxxx.txt` in the app's LocalState folder, with a temporary-folder fallback. Normal USB media access can hide this folder. No changes to phone access are required.

Field references include [WMS transport](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L2832-L2945), [SMS preference](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L3334-L3353), [NAS serving system](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/network_access_service_v01.h#L2179-L2229), [WDS attach](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L9940-L9974), [legacy IMSA](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.c) and [libqmi IMSA](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-imsa.json).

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

The build also generates two Legacy executables for the [0.3 regression tests](https://github.com/marsCatXdu/lumia_stuff/tree/ab22041c3adf2f036f4a3d14dbd231385d1b89ac/volte/probe). Only the 0.4 app goes into the package. The standalone 0.4 ARM executable performs the same queries and writes its report next to the executable when possible.

Tests check the APPX block hashes, execute both ARM builds with synthetic endpoints and verify the request sequence, decoder and UI. With factory inputs, they check the original QCCI client, the WMRil and qcmbb8960 message layouts and the 925 WMS status parser. No phone, Windows service or modem runs in the VM.
