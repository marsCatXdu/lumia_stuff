# Lumia QMI Probe 0.2 for Windows Phone 8.1

A read-only test of the Lumia 925's Qualcomm radio interface. The first 0.1 handset test on an RM-892 with Windows Phone 8.10.12393.890 reached all six lookups and received eight QMI results. DMS succeeded. Two of the eight requests succeeded in total. Neither IMS nor IMSA returned a successful result. The phone's firmware revision and operator were not established by that test.

The probe never dials, requests IMS registration, edits a profile or writes modem settings. No OEM binaries are bundled. It writes an app-local text file and debugger output, with no upload function. It excludes raw response bytes, revision strings, subscriber and cell identifiers, and free-text fields.

## Run on a phone

1. With 0.1 already installed, **update in place** to retain the old report. Close the app, connect over USB with the screen awake and run [update.cmd](update.cmd) next to the extracted `LumiaQmiProbe.appx`. The script only calls the WP8.1 SDK's `AppDeployCmd.exe /update` command. Alternatively, select Update in the deployment tool. Avoid uninstalling if the old report matters.
2. For a first install use the normal WP8.1 Application Deployment tool, Device target. The ARM development package is unsigned. Use your tool's normal signing procedure if required. Identity and publisher (`CN=LumiaStuff`) match 0.1.
3. With the same SIM and network conditions as the previous run, launch **Lumia QMI Probe**. For an LTE baseline, turn Wi-Fi off and wait until LTE is available. Keep the screen awake. A blank screen during the queries is possible. Each request has a two-second timeout. Open and close time is additional.
4. Capture the first dialog. Dismiss it for a second page of details if a client opened. Capture that too. Dismiss the final dialog to exit. An empty lookup or loader failure needs just one screenshot.

Deployment and active modem results for 0.2 still require a handset test. Development deployment tools can differ in how they handle existing data. If the update fails, capture the exact error before reinstalling anything.

## Reports

On a phone with the Data partition already mounted, look under `\Users\DefApps\APPDATA\Local\Packages\LumiaStuff.LumiaQmiProbe_*\LocalState\`. The phone OS prefixes this path with `C:\Data`. A normal USB media view may hide private app folders. There is no need to change phone permissions for this test.

Files are named `LumiaQmiProbe-xxxxxxxx.txt`. A full report ends with `[end]`. The APPX checks up to 64 matching files in its own LocalState, skips reparse points and files over 8 KiB, and displays the latest complete 0.1 control results it can parse. It reads only numeric results into the summary. The older report stays untouched. A missing history line can mean the file was inaccessible, incomplete or removed during deployment. Temporary-folder logs are outside this search.

The optional standalone ARM executable takes no arguments and writes next to the executable, falling back to the temporary folder. The APPX is independent of it.

## Read the dialogs

A query displays `OK` for a successful result, `Qn` for QMI error n, `Tn` for transport status n, `bad` for a malformed result, or `-` for skipped. A `?` means no usable field was returned. A reported zero is distinct from a missing field. Message IDs below are hexadecimal. The logs and status codes use decimal.

| Row | Requests or fields, left to right |
|---|---|
| DMS, NAS | Revision control 23, System Info 4D, IMS Preference Status 73 |
| Voice, WDS | Voice Supported Messages 1E, Get Config 41, WDS Supported Messages 1E, Packet Service Status 22 |
| LTE, V/I/D | LTE service status, voice support on LTE, IMS voice availability, LTE voice domain from NAS 4D |
| Pref | VOICE domain preference. 0 CS only, 1 PS only, 2 CS preferred, 3 PS preferred |
| RAT, V/S | Current radio interface from NAS 73 (8 is LTE), IMS preference bits for voice and SMS |
| IMS | Transport.instance followed by SIP 25, registration manager 26, VoIP 29 and QIPCALL 37 |
| IMSA | Transport.instance followed by registration 20 and service status 21 |
| Caps IMS/A | Supported Messages 1E for IMS and IMSA respectively |
| VoLTE, State or Reg, Voice | QIPCALL enable flag, newer registration enum or legacy boolean, voice availability and voice RAT |
| 0.1 N/V/W | Previous NAS 4D, VOICE 1E and WDS 1E, only when available |

The second page lists endpoint counts in DMS, NAS, VOICE, WDS, IMS, IMSA order. Routes are the four control services in the same order. IMS and IMSA byte counts follow their first-page command order. Seven bytes can hold only the standard result TLV. Zero means no reply bytes were recorded. IMS detail is optional one-byte TLV 10 on a failed settings query. Interpret it as a settings cause only with the corresponding QMI cause-code error. Alternate IMS and IMSA rows, when present, use separate responses and fields.

An advertised message, a successful GET, a configured preference, IMS registration and a working LTE call are separate observations. A failure of 1E alone cannot determine whether ordinary service operations work. The [QMI error table](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html) defines error 3 as internal and 71 as invalid command. Error 213 remains unclassified. A 0.1 screen showed the first nonzero error only in its final QMI line. The new display identifies each request individually.

| Exit | Meaning |
|---|---|
| 0 | Some successful GETs and no recorded open, query or release failures. A service may still be absent |
| 1 | Partial success |
| 10 / 11 | DLL path or load error / missing export |
| 12 | No endpoints visible. Denied access can produce this result |
| 13 | Visible services, zero valid QMI replies |
| 14 | Valid QMI replies, all returned errors |
| 15 | No usable log at the end of an otherwise successful run |

## Interface and checks

The six fixed services are DMS 02/1, NAS 03/1, VOICE 09/2, WDS 01/1, IMS 12/1 and IMSA 21/1 (service ID / protocol major). [The RM-892 tables](../results/services.csv) include NAS 73, VOICE 41 and IMS 25, 26 and 29. IMS 37 and an IMSA table were absent from the selected Windows radio DLL. The probe uses v4 service headers, six-argument client initialization and the raw QCCI API. The only nonempty request is VOICE Get Config. Its four bytes `18 01 00 01` ask for the voice domain in the reply.

The reference client registers IPC at transport 0 and QMUX in slots 1–6. The probe considers up to eight listed endpoints per service. It queries the first that opens and, only for IMS and IMSA, tries one route of the other transport family if listed. This is a maximum of 15 primary GETs plus eight alternate GETs. It never constructs an unlisted endpoint. Release failure stops the run. Transport assignments may differ in other DLLs.

Field references include [NAS](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/network_access_service_v01.c), [VOICE](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.c), [legacy IMSA](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.c), [IMS settings](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.c) and [libqmi IMSA](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-imsa.json).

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

Tests check the APPX block hashes and ARM image, run both programs under Unicorn and simulate errors, route differences and retained logs. The optional tests run the reference client with denied device opens, simulated timeouts and synthetic replies. They also encode the voice selector and two synthetic responses using the original RM-892 Qualcomm encoder and WMRil tables. These tests do not execute Windows deployment, model real AppContainer permissions or communicate with a live modem.
