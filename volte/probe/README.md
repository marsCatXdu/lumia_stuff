# Lumia QMI Probe 0.20

**Read-only WP8.1 ARM diagnostic for the Lumia 925 RM-892.** The [factory driver](../analysis.md#how-the-rm-892-chooses-a-data-profile) requests an IPv4v6 profile with the literal APN value `APN` and the persistence flag cleared. This build checks if that pattern is visible and whether the phone has the same broadband driver on disk. The [instant return from 0.19](../analysis.md#probe-019-on-the-rm-892) requires no repeat.

The unsigned app has been tested in ARM emulation only. It never requests a connection, creates or changes a profile, subscribes to events, attempts IMS registration, places a call or changes radio settings. It cannot enable VoLTE.

## Run once

1. Close 0.19 and leave it installed. Extract the ZIP on the PC and keep the APPX intact. Connect the unlocked phone by USB. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep the old app installed and note the error.
2. Use the same SIM with working LTE data, Wi-Fi off and no active call. Keep the APN settings unchanged. Choose **Start** once and keep the app open until the result. Cancel or Back leaves the driver file and radio interfaces unopened.
3. Capture the full result dialog. A screenshot is sufficient. No phone identifiers, SIM details, APN settings pages or local logs are needed.

## Read the result

| Row | Meaning |
|---|---|
| 925 SG MBB | `same` or `diff` compares the installed broadband driver file with the Singapore factory file. E followed by a number reports a comparison error. Profile reads are independent. |
| WDS, List | Transport and instance followed by the result and total number of listed 3GPP profiles. |
| P followed by a number | Actual slot index, read result, PDP type and APN category. An explicit disabled flag adds `off`. |
| APN, apn~ | Exact uppercase placeholder value or a case variant. An IPv4v6 match is a clue. It cannot identify who owns the profile or whether it persists. |
| ims, other, empty | Exact `ims` ignoring case, another nonempty value or a zero-length value. A qualified name like `ims.example` is `other`. |
| Rel, Exit | WDS client release and overall completion. Zero for both means all listed slots were read, the comparison ran and the client was released. A different digest is still a completed comparison. |

A question mark means an absent field. A dash indicates a skipped operation. `Q` reports a QMI error, `T` a transport problem and `bad` a malformed reply. Exit 1 indicates partial coverage, a failed read, comparison error or release failure. Exit 10 or 11 indicates a client library problem, 12 or 13 a WDS lookup or open failure, and 15 an unavailable local log after otherwise successful checks.

## Scope and privacy

[The file check](src/compare_driver.c) reads `System32\\DRIVERS\\qcmbb8960.sys` and compares its SHA-256 locally. The [profile code](src/profiles.c) uses only WDS Get Profile List and Get Profile Settings. It skips labels and unrelated fields, classifies APNs in memory and clears the app reply buffer after each request. Numeric results and categories go to a local log. Nothing is uploaded. No raw profile strings, credentials or subscriber identifiers are displayed or saved by the app.

Only the first eight distinct listed indices from 1 through 254 in ascending order are eligible. The list must be complete and contain only unique 3GPP entries. An invalid list stops the test. A malformed settings reply or transport error stops further reads. A QMI rejection allows the next listed slot to be checked. Leave the profiles unchanged regardless of the result.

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

The build uses Zig's Clang and LLD for Thumb-2. The app and its APPX are created in `build/`. Place `update.cmd` alongside the APPX if updating via the script. No OEM input is needed for building. For optional stock tests, use the [replay preparation step](../README.md#replay-the-arm-experiment) under `volte/` to populate `inputs/` once, then repeat the tests.

Only 0.20 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare and Startup are regression targets for 0.3 through 0.19.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.

[0.17 tests](tests/test_watch.py) check the consent dialog, directory guards, publication, cleanup, timeouts and header handling. The optional driver test exercises the stock RM-892 local name table, control records, data notification and packet read in a separate ARM VM.

[0.18 tests](tests/test_comparison.py) run synthetic link failures through the original driver, verify the IPC endpoint mapping and compare the four phases using the original QCCI client with simulated requests to the host. They also exercise consent, conflicts, status changes, cancellation and removal failures.

[0.19 tests](tests/test_startup.py) exercise both clients with the original 925 QCCI library and simulated modem replies. [Initializer tests](tests/test_initialization.py) compare the two radio drivers when client open, transport and decoded QMI outcomes differ. [Factory template tests](tests/test_provisioning.py) check coverage and distinguish omitted settings, explicit zeros and file deletions.

[0.20 tests](tests/test_fallback.py) check the ARM dialog, consent, driver comparison, bounded slot selection, malformed lists, errors, cleanup and wire requests through the original client. The [connection tests](tests/test_connection.py) exercise the Singapore driver with simulated adapter state and no modem. [Wi-Fi Calling tests](tests/test_movial.py) check the T-Mobile 925 media prerequisites, SIP headers and radio commands offline. Neither driver experiment ships in the app.
