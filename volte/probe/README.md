# Lumia QMI Probe 0.28

**Live test for a spare Lumia 925 RM-892 on Windows Phone 8.1.** After **Start**, the app can create a temporary modem profile and request one secondary IPv4 connection to `ims`. It samples the same connection, tries to stop it and tries to remove the new profile. **Mobile data may drop or incur charges. A profile or connection can survive a failed or interrupted run.** This unsigned ARM build has only been tested in emulation.

[0.27](../analysis.md#probe-027-on-the-rm-892) found a separate IPv4 address on the modem, no corresponding preferred address on the active Windows cellular interfaces and no IPv4 IMS proxy. The [original Windows driver](../analysis.md#profile-selection-before-windows-activation) selected a temporary IPv4-only profile directly in the simulated IPv4 case. With the previous dual-stack profile it prepared to change a fallback slot.

[0.28](../analysis.md#probe-028-design) checks the IPv4-only profile on the modem. It verifies an explicit PDP value of zero twice before the same embedded IPv4 Start on 1.16. It does not ask Windows to activate the connection, edit P1–P5, attempt SIP registration or change VoLTE settings. The Windows P6 match may still be zero.

## Run once

1. Only proceed if you can tolerate disruption on the test phone and have another means of calling. Leave 0.27 installed and close it. Extract the ZIP on the PC. Connect the unlocked phone by USB. Choose **Update** in the same deployment tool and select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.27 installed and note the error.
2. Keep all SIM and APN settings unchanged. On home LTE, with Wi-Fi off, no active call and no dependent data sessions, load a fresh web page over cellular. Skip the test if roaming, if data is unreliable or if the risks are unacceptable.
3. Launch 0.28. **Cancel** is the default. Back or Cancel at the prompt exits before modem access. To run, tap **Start** once. Keep the app in front and the phone unlocked until the result. Allow about two minutes. An early refusal can return immediately.
4. Capture the result screen, then check that a new page still loads over cellular. The screen and whether browsing still works are sufficient. No carrier, phone, SIM, APN, address or raw log details are needed.

**If you see Exit 4, CHECK CLEANUP, a missing final screen, or loss of service, do not repeat the test or delete any profiles by hand.** Save the screen if possible. If data fails to recover after the app finishes, restart the test phone and recheck ordinary data. A restart cannot verify removal.

## Read the result

Start time measures the local synchronous request in milliseconds. The trial uses the same embedded call type as 0.27. `IMS v4 only` means the temporary profile and the connection both requested IPv4. A refusal at `flags` or `recheck` can indicate missing or mismatched profile fields. On success, the top line shows the temporary profile slot. Read the three samples from left to right. Targets are immediately after Start and about 1 and 4 seconds later. The app stops sampling early if the trial, P1 or route checks fail, or if driver calls take too long.

| Field | Meaning |
|---|---|
| Read, t | Number of validated samples on the same handle and elapsed milliseconds at the final trial read when all three pass. Each counted sample requires a connected link, matching slot and APN, family 4 and a candidate IPv4 address. |
| PCO, IM | Request flag for proxy information via PCO and the runtime IM CN flag. Neither establishes registration. |
| Proxy4, N, V6 | IPv4 proxy, proxy name and IPv6 proxy counts per sample. |
| Eq | 0 for distinct P1 and trial IPv4 addresses, 1 for equal addresses. |
| Win | Each digit reports a preferred IPv4 address match on an up cellular interface. 1 is the default, 2 is another, 3 is both, 0 is neither. |
| IMSA | Registration and service query outcomes. R gives the legacy registration flag and registration enum. V gives the voice service enum. Errors leave the fields unknown. |

For example, `Win P1 111 P6 000` with `Eq 000` means Windows listed the working P1 address on all three reads and never listed the distinct P6 address on an eligible interface. `P6 222` would indicate a different up cellular interface. This test alone cannot prove whether a socket can use that path. A missing P1 control or equal addresses make attribution uncertain.

A question mark means unavailable, zero is an explicit value and a dash means skipped. Q denotes a QMI failure, X an extended profile error, T a transport error and `bad` an invalid reply. On refusal or rejection, `Gate` gives the last condition tested and `Temp` the profile creation and verification status. `Limit` reports backoff before creation and again after a definite rejection with the target down. Only a clear list (0) permits creation.

| Exit | Meaning |
|---|---|
| 0 | Three validated samples. The final read has both flags set and an IPv4 proxy candidate. Teardown and primary checks passed. Windows address matches and IMSA results are separate diagnostics. This exit cannot establish VoLTE. |
| 1 | No connection start. See `Gate` and `Temp`. A profile may already have been created and removed. |
| 2 | The Start request returned an explicit QMI failure. `Reason` gives the reported basic cause and verbose type/value if present. A local refusal is possible. |
| 3 | Start returned a handle. Fewer than three samples passed or the final read lacked one of the required flags or an IPv4 proxy candidate. Teardown passed. |
| 4 | Session state, cleanup, client release or ordinary data checks are uncertain. Stop testing. |
| 10, 11, 15 | Library load, export lookup or local log setup failed before the attempt. |

**Do not repeat a failed trial.** A clean Exit 3 with Read 3 still means the modem accepted the requested profile and reported the expected session on all three reads. A missing proxy or clear IM flag can account for Exit 3. Stop testing on any uncertain cleanup or service interruption.

`Stop` uses only the returned session handle. `Down` checks disconnection. `Drop` reports deletion of the verified new profile and `List` checks the original five indices. On a definite Start rejection there is no handle to stop. `P1` and `Route` summarize sampled WDS and Windows cellular default interface checks. `Rel` covers client release. These snapshots cannot prove uninterrupted browsing or routing to the IMS proxy.

## Scope and privacy

The [session code](src/session.c) and [wire format](src/session_fields.c) restrict the test to one attempt per process. It requests nonpersistent storage, never requests modification or deletion of P1–P5 and never sends a global stop. A separate client checks that IPv6 is idle on the target before profile creation, connection start and removal. The trial client stays on IPv4. The modem may ignore a requested setting. The app cannot guarantee cleanup after suspension, timeouts or lost replies.

Only status, counts and numeric diagnostics are displayed or saved locally. The app does not log profile names, addresses, proxy names, interface IDs, call handles or raw replies. There is no upload. A live connection request interacts with the modem and may reach the mobile network. The app sends no traffic to an IMS proxy.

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

Only 0.28 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4 and Samples are regression targets for 0.3 through 0.27.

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
