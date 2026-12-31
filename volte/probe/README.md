# Lumia QMI Probe 0.19

[Probe 0.18](../analysis.md#probe-018-on-the-rm-892) saw the same two errors in all four phases. The [factory 1520 radio driver](../analysis.md#what-the-1520-initializers-actually-check) requests a different combination of notifications from the one tested in 0.6. This build measures the individual replies and checks for a change in IMS status.

**Optional test for an idle WP8.1 Lumia 925 RM-892.** This unsigned ARM app temporarily requests notifications on two of its own clients. It does not enable VoLTE, initiate IMS registration, place a call, request a bearer, publish services or change any APN or radio setting. Use a test device where an interruption is acceptable. Tested in ARM emulation only.

## Run once

1. Close 0.18 and leave it installed. Extract the ZIP on the PC and keep the APPX intact. Connect the unlocked phone by USB. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.18 installed and record the error.
2. Use the same SIM with working LTE data, Wi-Fi off and no active call. Keep the settings unchanged. Choose **Start** once. Cancel and Back leave the radio interfaces unopened. Keep the screen awake and the app in the foreground until the result.
3. Capture the full result dialog. A screenshot is sufficient. If either **Off** command fails, release fails or the test is interrupted, stop there and report what happened. Restore normal service with a regular restart if needed.

## Read the result

| Row | Meaning |
|---|---|
| IPC IMS/A | Client setup codes in IMS settings and IMS application order. Both must be zero for the main test. |
| Pre 26, Post 26 | Registration manager GET before the requests and again before cleanup. Test is the optional IMS test-mode flag. It says nothing by itself about current registration. |
| 20/21 | IMSA registration and service status GETs for that sample. A successful reply can still lack individual fields. |
| R, V | Shown when at least one IMSA GET succeeds. R gives the legacy registration flag and state. V gives voice service status and radio technology. |
| IMS 2A, IMSA 22 | Notification requests on the two clients. Off shows the matching cleanup request. After a definite rejection, Off is skipped. |
| Wait, Events | Requested wait in seconds and counts of IMS 2E, IMSA 24 and IMSA 25 indications over the client lifetime. No extra wait if both requests were rejected. |
| Rel, Exit | Release codes in IMS/A order. A complete comparison with clean releases shows Rel 0/0 and Exit 0 even if the modem rejected every request. |

Message numbers are hexadecimal. Results are decimal. `OK` means that operation succeeded. `Q3` is a QMI internal error. `T` indicates a transport error, `bad` an invalid reply, `?` an unknown field and `-` a skipped step. Exit 1 means the comparison or cleanup was incomplete. Exit 10 or 11 means the client library or an export was unavailable. Exit 15 means the app could not open the local log after an otherwise complete run.

## Scope and privacy

[The worker](src/startup.c) runs only after explicit consent. It counts notification IDs without reading their payloads. [The client](src/status_pair.c) uses two fresh IPC connections to node 0 and clears the reply buffer after each request. It reads only the status fields listed above, skips the user settings GET and never reads SIM records. It logs numeric results locally. It uploads nothing.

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

Only 0.19 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch and Compare are regression targets for 0.3 through 0.18.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.

[0.17 tests](tests/test_watch.py) check the consent dialog, directory guards, publication, cleanup, timeouts and header handling. The optional driver test exercises the stock RM-892 local name table, control records, data notification and packet read in a separate ARM VM.

[0.18 tests](tests/test_comparison.py) run synthetic link failures through the original driver, verify the IPC endpoint mapping and compare the four phases using the original QCCI client with simulated requests to the host. They also exercise consent, conflicts, status changes, cancellation and removal failures.

[0.19 tests](tests/test_startup.py) exercise both clients with the original 925 QCCI library and simulated modem replies. [Initializer tests](tests/test_initialization.py) compare the two radio drivers when client open, transport and decoded QMI outcomes differ. [Factory template tests](tests/test_provisioning.py) check coverage and distinguish omitted settings, explicit zeros and file deletions.
