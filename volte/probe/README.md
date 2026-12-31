# Lumia QMI Probe 0.18

The [0.17 RM-892 result](../analysis.md#probe-017-on-the-rm-892) showed clean local DCM publication and no request during an eight-second wait. The [925 driver can return success](../analysis.md#what-the-publication-result-measures) even when a link never transmits the control. Does the IMS status response change when both host services are advertised?

**Optional active test for an idle WP8.1 Lumia 925 RM-892.** This unsigned ARM build briefly advertises IMS data management (DCM) and media (RTP) services. It cannot serve the requests. A modem request could time out or retry. Skip this experiment if you rely on this phone for calls or uninterrupted service. The app cannot enable VoLTE.

## Run once

1. Close 0.17 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB, choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.17 installed and record the error.
2. Use the same SIM with working LTE data, Wi-Fi off and no call in progress. Keep APNs and radio settings unchanged. Cancel or Back on the first dialog exits without opening the radio interfaces. Choose **Start** only if you accept the risk of a brief interruption. Keep the app open and the screen awake. Allow time for the status reads and cleanup around the shared eight-second observation window. Do not place a call.
3. Capture the full result dialog. In a complete run, expect **Drop OK/OK**, **Close OK/OK** and **After 0/0**. A dash means the step was skipped. If the app reports **Skipped**, it never attempted publication. If cleanup fails after publication, the final state is unclear, the app is interrupted or it displays **Stop. Restart phone.**, stop and restart the phone normally. Do not repeat the experiment.

## Read the result

| Row | Meaning |
|---|---|
| IMSA N0, D/R | IMS status endpoint on node 0 and counts when checking for pre-existing DCM and RTP providers. An existing provider blocks publication of that name. |
| Pre, DCM, Both, Post | Each pair shows IMSA registration and service status GET results. The same client is used before publication, with DCM, with DCM plus RTP, and after cleanup. Each move to another publication stage requires Q3/Q3. |
| Optional R and V row | First phase with a successful GET. R shows the legacy registration flag and registration enum. V shows voice availability and radio technology codes. Missing fields remain unknown. |
| DCM or RTP in D or B | Port with a data notification during the DCM-only or combined stage. Msg is a decimal request code only for a correctly framed node-zero request. Late means the completion raced the end of the observation. |
| Add, Drop, Close, After | In DCM/RTP order, publication, withdrawal, port close and a fresh lookup. If DCM alone changed the result, the RTP add and removal are skipped. |
| Err, Rel, Exit | First local error on each port, QMI client release status and overall outcome. |

Q3 means a QMI internal error. `OK` indicates a successful status query. Registration and actual calls require separate evidence. T marks a transport error and `bad` marks an unusable reply. A question mark means unknown. Exit 0 means the scheduled comparison finished. Exit 1 covers a guard, a partial run including early packet detection, or an error. Codes 10 and 11 indicate client loading problems. Exit 15 indicates a local log file could not be opened after otherwise successful checks.

## Scope and privacy

[status_pair.c](src/status_pair.c) makes only IMSA 0x20 and 0x21 GETs. [watch.c](src/watch.c) operates two separate IPC ports and reads at most one incoming packet. The completed packet and status buffers are cleared. Only header classifications, status fields, counts and errors go into the local report. It excludes subscriber data, ports, transaction numbers, packet contents and APNs. No log export is needed. The app never replies to a host request, configures a network, requests bearer activation, accesses SIM records or makes a call. It uploads nothing.

[The experiment](../analysis.md#probe-018-comparison) uses an eight-second observation budget. Windows scheduling, suspension, stalled calls and cleanup can lengthen the actual time. An idle run cannot establish whether the modem learned either name.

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

Only 0.18 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields and Watch are regression targets for 0.3 through 0.17.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.

[0.17 tests](tests/test_watch.py) check the consent dialog, directory guards, publication, cleanup, timeouts and header handling. The optional driver test exercises the stock RM-892 local name table, control records, data notification and packet read in a separate ARM VM.

[0.18 tests](tests/test_comparison.py) run synthetic link failures through the original driver, verify the IPC endpoint mapping and compare the four phases using the original QCCI client with simulated requests to the host. They also exercise consent, conflicts, status changes, cancellation and removal failures.
