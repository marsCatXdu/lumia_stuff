# Lumia QMI Probe 0.12

On the Lumia 925 RM-892, [0.11](../analysis.md#probe-011-on-the-rm-892) identified P1 as the default and found a different APN in P2. [Three OEM IDs](../analysis.md#is-p2-exclusive-to-ims) select P2 in the factory driver's 3GPP read path. This build checks whether any visible Windows cellular entry pairs a matching ID with the P2 APN.

**Unsigned development build for WP8.1 ARM.** Tested in emulation only. It reads settings and saves a local diagnostic report. It never edits profiles, requests a data session, places a call or enables VoLTE.

## Run

1. Close 0.11 and leave it installed. Extract the ZIP on the PC. Leave the APPX intact and connect the unlocked phone over USB.
2. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.11 installed and record the error.
3. Turn Wi-Fi off. Confirm a fresh page loads on LTE with mobile data on. Launch the app once and capture the one result dialog. Partial results are useful. No log export or APN edit is needed.

## Read the screen

Start with `CM 4/4`, the read count and `Data ID P1/all`. Under the same conditions as 0.11, expect at least one match for the data ID and P1. A missing control or partial read makes a negative result inconclusive.

| Row | Meaning |
|---|---|
| WDS, Exit | Transport and instance, then overall result. |
| P1, P2, Diff | Status of each modem settings read. Diff 1 means their APNs differ, 0 means equal, ? means unknown. |
| P2 APN, Name | Separate hints for the P2 APN and profile label. `ims` is exact, `ims.*` recognizes an initial label, `voice` recognizes VoLTE or three alternate template strings. Data, MMS, Ut, shared and SOS are also lexical hints only. An unrecognized value is labeled `other`. |
| CM, Read | Successful cellular provider lists out of four. Read counts valid configurations out of the entries listed in validated lists. |
| APN P1/P2, ? | Separate counts of Windows APNs matching P1 and P2. The last number counts empty or unusable Windows APNs. |
| Data ID P1/all | Windows entries with the known data ID and P1 APN, divided by the number with that ID. This is the positive control. |
| IMS ID P2/all | Entries with both the template IMS ID and P2 APN, then all entries with that ID. For example, 1/1 means the only such entry matches. 0/1 means the entry exists but its APN did not match or was unavailable. 0/0 means no such ID was seen. |
| Alt ID P2/all | Same comparison for the two other IDs that can select P2. |
| Tag v and Tag m | Same comparison for name suffixes used by some voice and MMS templates. These checks allow an optional decimal variant before `@WAP`. Naming practices can vary. |
| CM err, Release | First Windows error and WDS client release status. Zero means success. |

Counts overlap. One entry can carry the IMS ID and the v tag. A question mark in a count means there was no usable comparison. Missing or empty strings never count as matches. APN equality is case-insensitive over the entire printable ASCII string.

`Q` is a modem service error, `X` an extended profile error, `T` a transport error and `bad` an unusable response. For Windows, W and I indicate load or initialization errors, E an enumeration error and C a configuration read error. L13 and V13 flag invalid lists or records, A13 an unreliable APN, and B234 the total read limit. Values are decimal.

Exit 0 requires the P1 data control, usable P1 and P2 reads, successful WDS release and no recorded Windows errors. Exit 1 means partial results. Codes 10–13 indicate QCCI load, export, discovery and client-open failures respectively. Exit 15 indicates a local report error after otherwise successful checks. A successful probe cannot establish IMS registration or confirm a working call.

## Implementation and privacy

The [WDS code](src/roles.c) reads only slots 1 and 2, with a two-second QCCI timeout per request. The [inventory](src/inventory.c) requests the four provider types used by the stock cellular configuration component. It reads at most 32 configurations in total. Windows may limit what the app can see.

Records can contain private fields. The app ignores unrelated fields, clears the records and name lists and erases the temporary APN comparison strings. It writes status codes, categories and counts to the debugger and a new `LumiaQmiProbe-xxxxxxxx.txt` in LocalState with a temporary-folder fallback. Raw responses, names, APN strings, GUIDs, account fields and subscriber identifiers are never logged. Nothing is uploaded.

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

Only 0.12 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles and Roles are regression targets for 0.3 through 0.11.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [The app tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.
