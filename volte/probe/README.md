# Lumia QMI Probe 0.5 for Windows Phone 8.1

A read-only diagnostic for the Lumia 925 RM-892. [Version 0.4](../analysis.md#probe-04-with-working-mobile-data) returned two messaging errors while mobile data worked. Version 0.5 checks general SMS readiness immediately before and after those reads. It also repeats the [Mi 4 voice domain request](../analysis.md#what-the-mi-4-daemon-does-with-these-replies) and a separate TTY control in the same run. It cannot enable VoLTE.

## Run

1. Keep 0.4 installed. Close the app, unlock the phone and connect over USB. Extract the ZIP on the PC. Leave the APPX intact.
2. Use **Update** in the same WP8.1 tool that deployed 0.4. Alternatively, [update.cmd](update.cmd) next to `LumiaQmiProbe.appx` calls the WP8.1 SDK's `AppDeployCmd.exe /update` if available. If the update fails, keep the installed version and record the error. Use Deploy mode for a first installation.
3. Use the same SIM, switch off Wi-Fi and check that a fresh page loads on LTE. Launch **Lumia QMI Probe** and capture the single dialog. Dismiss to exit. The screen can be blank while the app waits for replies. Each request has a two-second timeout plus client setup and release time.

The unsigned ARM development package retains the 0.4 product identity and publisher. Version 0.5 has been tested in emulation only.

## Read the screen

`OK` indicates a successful result, `Qn` a QMI error, `Tn` a transport error, `bad` an invalid result and `-` a skipped request. An unavailable or unusable field shows `?`. Zero is a returned value. Message IDs below are hexadecimal. Displayed numbers are decimal.

| Row | Interpretation |
|---|---|
| LTE, V/I/D | NAS 4D. LTE 2 means available. The three values are LTE voice support, IMS voice support and LTE voice domain. Domain 1 means IMS, 3 means 3GPP |
| NAS, Net/PS | Outcomes for 4D, 24 and 73. Net 1 means registered. PS 1 means attached |
| RAT, V/S | NAS 73 radio technology (8 for LTE) and bits for voice and SMS preferring IMS |
| Voice D/T | VOICE 41 outcomes for domain only and TTY only. Both use the same client |
| Pref, T field | Domain preference from D (0 CS only, 1 PS only, 2 CS preferred, 3 PS preferred). T field 1 means T returned its field. The TTY setting itself is discarded |
| IMS, Flag | Transport.instance and outcomes for 29 VoIP and 37 QIPCALL. Flag is the optional VoLTE setting from 37 |
| WMS | Transport.instance and outcomes for messaging transport status 48 and network registration 4A |
| Ready | WMS 5C results and readiness values before and after 48/4A. 0 means neither service ready, 1 means 3GPP, 2 means 3GPP2, 3 means both |
| SMS reg, Type, Net | WMS 48 registration bit and transport (0 IMS). 4A network status (0 no service, 1 in progress, 2 failed, 3 limited, 4 full) |
| IMSA | Transport.instance and outcomes for registration 20 and service status 21 |
| Reg or State, Voice | Legacy registration flag or newer state when supplied. IMSA voice service status and radio technology are independent |
| GETs, Exit | Successes divided by valid QMI results. Errors count as replies. At most 13 reads |

For example, `Ready OK/OK   1/1` together with `WMS 1.16 Q52/Q52` would mean 3GPP SMS was ready at both checks while the transport queries still reported device not ready. `0/0` would mean the SMS service reported itself unready both times. A change between samples makes timing relevant. `SMS reg 1` with `Type 0` indicates IMS messaging registration. None of these outcomes alone establishes voice registration.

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

The fixed allowlist uses NAS (03/1), VOICE (09/2), IMS (12/1), IMSA (21/1) and WMS (05/1), given as service ID / protocol major. Each service uses the first listed endpoint that opens. Eleven GETs have empty bodies. Two VOICE GETs carry one field selector each. The [test plan](tests/test_controls.py) lists every request in order. Release failure stops the run.

The probe never reads SMS contents, initiates registration, starts a data session, dials, edits profiles or writes modem configuration. It outputs selected numbers only, without APN strings, IP addresses, raw frames, subscriber or cell identifiers. It writes a new app-local report and debugger output, with no upload. Earlier reports are left alone. The screenshot is sufficient.

The report is named `LumiaQmiProbe-xxxxxxxx.txt` in the app's LocalState folder, with a temporary-folder fallback. Normal USB media access can hide this folder. No changes to phone access are required.

Field references include [SMS readiness](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L4027-L4076), [WMS transport](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L2832-L2945), [voice domain](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.h#L5935-L5944), [NAS preference](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/network_access_service_v01.h#L12889-L12936), [NAS serving system](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/network_access_service_v01.h#L2179-L2229) and [IMSA](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-imsa.json).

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

Only 0.5 is packaged. The Legacy and Status binaries exercise the 0.3 and 0.4 regression tests. The standalone 0.5 ARM executable performs the same queries and writes its report next to the executable when possible.

Tests check APPX block hashes, ARM execution, request bodies, field decoding and the dialog. With the pinned inputs, they run the 925 QCCI raw client through an in-memory transport, verify the 925 WMS response layout and error mapping, and exercise the Mi 4 daemon's request builders and callbacks with synthetic replies. No Windows service or modem runs in the VM.
