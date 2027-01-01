# Lumia QMI Probe 0.29

**Read-only check for a Lumia 925 RM-892 on Windows Phone 8.1.** This unsigned ARM package has been tested in emulation. It reads modem status and profile metadata. It cannot start or stop a data connection, edit profiles, request Windows activation, send SIP or place a call.

[0.28](../analysis.md#probe-028-on-the-rm-892) established that the modem accepts a temporary IPv4-only P6. The separate address never matched the sampled Windows interface table and no IPv4 proxy appeared. In the [factory driver replay](../analysis.md#why-a-matching-p6-is-insufficient), a Windows activation could still prepare a change to a second, 3GPP2 profile even after selecting P6. This build checks the second profile family without trying that activation.

## Run once

1. Close 0.28. Extract the ZIP on the PC, connect the unlocked phone by USB and use **Update** in the same deployment tool. Select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep the installed version and note the error.
2. Use the idle test phone on home LTE with ordinary mobile data working and Wi-Fi off. Keep the existing SIM and APN settings. No call or prior run of 0.28 is needed.
3. Launch **0.29** and tap **Start** once. Cancel or Back exits before modem access. Keep the app in front until the result. Most replies should arrive quickly. Allow about a minute if a request times out.
4. Share only the result screen. No carrier details, raw log, APN names, addresses, phone or SIM identifiers are needed. Do not change profiles based on this result.

## Read the result

The left column refers to the previous test channel 1.16 and the right to the Internet channel 4.19 from earlier runs. The app checks these fixed endpoints. Their roles can change.

| Field | Meaning |
|---|---|
| Link | 1 disconnected, 2 connected. The earlier baseline was 1/2. |
| LTE row | 1 for a single 3GPP row with the LTE bit and 3GPP preference. 0 for a different array. A multi-row reply can still include LTE. |
| P1-5 only | 1 if the 3GPP inventory on 1.16 contains exactly slots 1 through 5. |
| 3GPP2, Same | The two type 1 list counts and whether their sets of indices match. Identical sets do not prove identical settings or ownership. |
| Read | Successful settings reads out of the type 1 count on 1.16. Above 16 entries, the app skips all settings reads. It stops on the first failed settings read. |
| Missing | Rows without an APN or PDN type among a complete set of reads. |
| ims v4, Off | Exact lowercase `ims` and IPv4 candidates under the replayed selector, followed by matching rows explicitly disabled. An absent enable flag passes this specific driver branch. |
| APN dual | Count with literal `APN` and PDN type 2, as in the factory placeholder request. |
| Release | Clients closed out of clients opened, or an error. |

A plus sign marks a lower bound from incomplete data. A question mark means unknown. A dash means skipped. Q indicates a modem error, T a transport error, and bad a missing required field or invalid reply. Exit 0 means the requested reads completed with consistent type 1 lists and complete selector fields. It does not require a match or prove safe activation. Exit 1 indicates a partial or inconsistent run, limit or release failure. Exit 10–13 indicates a loader, discovery or open failure. Exit 15 indicates local report failure.

## Scope and privacy

The [reader](src/profile_check.c) permits only WDS 0x22, 0x6B, 0x2A and 0x2B. The app reads settings only for listed type 1 indices on 1.16. Modem replies may include unrelated private fields. The app ignores them, wipes its reply buffer after each request and only reports counts, status and numeric diagnostics. It does not store returned labels, profile indices, APNs, account details or raw bytes in its log. No upload is implemented.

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

Only 0.29 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples and Only are regression targets for 0.3 through 0.28.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.

[0.17 tests](tests/test_watch.py) check the consent dialog, directory guards, publication, cleanup, timeouts and header handling. The optional driver test exercises the stock RM-892 local name table, control records, data notification and packet read in a separate ARM VM.

[0.18 tests](tests/test_comparison.py) run synthetic link failures through the original driver, verify the IPC endpoint mapping and compare the four phases using the original QCCI client with simulated requests to the host. They also exercise consent, conflicts, status changes, cancellation and removal failures.

[0.19 tests](tests/test_startup.py) exercise both clients with the original 925 QCCI library and simulated modem replies. [Initializer tests](tests/test_initialization.py) compare the two radio drivers when client open, transport and decoded QMI outcomes differ. [Factory template tests](tests/test_provisioning.py) check coverage and distinguish omitted settings, explicit zeros and file deletions.

[0.20 tests](tests/test_fallback.py) check the ARM dialog, consent, driver comparison, bounded slot selection, malformed lists, errors, cleanup and wire requests through the original client. The [connection tests](tests/test_connection.py) exercise the Singapore driver with simulated adapter state and no modem. [Wi-Fi Calling tests](tests/test_movial.py) check the T-Mobile 925 media prerequisites, SIP headers and radio commands offline. Neither driver experiment ships in the app.

[0.21 tests](tests/test_links.py) exercise consent, the two Windows tables, a synthetic single QMUX transport, independently failing layers, incomplete lists, cleanup and privacy. [Channel tests](tests/test_channels.py) verify the DSDT declarations, registry package, ARM adapter allocator, endpoint selection and Windows table sizing. These experiments run offline.

[0.22 tests](tests/test_transport.py) compare both releases with the original client lookup and QMUX version handler in separate ARM VMs. They observe the selected link before simulating client allocation and modem replies. They also check shuffled records, routing errors, Windows layer counts, access failures and client cleanup. The [IP Helper test](tests/test_channels.py) checks the layout of the factory interface stack table.

[0.23 tests](tests/test_active.py) verify both channel roles at the original QCCI allocation boundary with synthetic modem replies. They cover moving connections, missing or conflicting endpoint records, multiple connected links, changed snapshots, malformed proxy lists and privacy. [Encoder tests](tests/test_idl.py) check the runtime mask and proxy layouts.

[0.24 tests](tests/test_session.py) run the ARM app with modeled modem state and Windows interfaces. They cover cancellation, changed conditions, profile ownership, success, rejection, lost replies, failures during cleanup and the absence of sensitive fields in output. Optional tests exercise the original RM-892 QCCI and QMUX code with simulated device I/O. The [encoder tests](tests/test_idl.py) check the new wire fixtures independently.

[0.25 tests](tests/test_embedded.py) repeat the 0.24 scenarios with the embedded call type and add backoff checks, diagnostic failures, timer wrap and a simulated internal 204 response. The [driver tests](tests/test_connection.py) check the branch selecting the call type. The [encoder tests](tests/test_idl.py) independently verify the new request and response layouts.

[0.26 tests](tests/test_ipv4.py) exercise IPv4 and IPv6 field separation, mixed or invalid replies, missing backoff data, changes to the target IPv6 link, ownership checks and teardown on the ARM app. A [driver test](tests/test_connection.py) changes the IP family in the modeled factory builder. A separate [encoder test](tests/test_idl.py) checks the IPv4 wire format.

[0.27 tests](tests/test_settle.py) check timed reads on one session, delayed and transient proxy results, Windows address matching, unavailable or ambiguous controls, IMSA replies, cancellation and cleanup failures. [IP Helper tests](tests/test_channels.py) verify the unicast table and row layout against the factory ARM DLL.

[0.28 tests](tests/test_ipv4_only.py) reuse the 0.27 scenarios with an explicit IPv4-only profile. They exercise absent and incorrect PDP readback, changed ownership and a different assigned slot. The [driver replay](tests/test_publication.py) uses the pinned factory provider and miniport in ARM VMs with modeled OS services. No real network or driver is opened.

[0.29 app tests](tests/test_profile_check.py) check the GET allowlist, the real RM-892 client with synthetic I/O, refusal of ambiguous inputs, incomplete evidence, response erasure and cancellation. [Activation tests](tests/test_activation.py) exercise the provider's device picker and the miniport's LTE, profile selection and link indication paths offline. They stop before queuing a real command.
