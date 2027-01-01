# Lumia QMI Probe 0.30

**Optional live profile test for a spare Lumia 925 RM-892 running Windows Phone 8.1.** This unsigned build has only been tested in ARM emulation. It requests one nonpersistent 3GPP2 profile with a dummy APN, checks whether a separate label survives and attempts to remove the new entry. **A service interruption or leftover profile is possible.** Skip this test if you depend on the phone for service or cannot accept those risks.

[0.29](../analysis.md#probe-029-on-the-rm-892) reported twelve secondary profiles with no exact IPv4 `ims` match. In the [driver replay](../analysis.md#replaying-more-than-one-data-system), adding a matching profile let the driver proceed to Start without first requesting a fallback modification. This app checks whether we can identify and remove an extra profile on the actual phone. It uses a dummy APN ending in `.invalid`. It sends no Start, Stop, Modify, Windows activation, SIP or call request.

## Run once

1. Close 0.29. Extract the ZIP on the PC, connect the unlocked phone by USB and use **Update** in the same deployment tool. Select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep the previous package and note the error.
2. Use home LTE with Wi-Fi off, no active call and no dependent data sessions. Keep SIM and APN settings unchanged. Check that a fresh page loads on ordinary mobile data.
3. Open **0.30**. Cancel or Back at the prompt leaves the modem untouched. If you accept the risk, tap **Start** once. Keep the phone unlocked and the app in front until the result. It can return quickly. Allow up to two minutes for slow replies.
4. Capture only the result screen and check whether a new page still loads. No carrier details, raw logs, addresses, profile names or identifiers are needed.

**If the screen says CHECK CLEANUP or Exit 4, the result screen never appears, or service is affected, stop. Do not repeat the test or delete profiles by hand.** Keep any result screen. If mobile data stays down after the app finishes, restart the spare phone and check service. Restarting does not verify profile removal.

## Read the result

| Field | Meaning |
|---|---|
| Gate | OK means the preflight passed. Another description identifies where the test stopped. |
| Rows / LTE / other | For each channel, total rows, 3GPP rows with the LTE bit, and active 3GPP2 rows. Inactive rows count only toward total. |
| Create | OK for an accepted fresh type 1 index. Q is a modem rejection, X an extended code, T a transport error, bad an invalid or ambiguous reply. |
| New / Own | 1 for the expected index change in both views. 2 for two exact dummy APN readbacks. |
| v4 / Label | Both should be 1 after two reads. A missing or different PDN label can be detected while the disposable APN still allows safe identification. |
| Drop / Lists | Deletion status and whether both sets of profile IDs returned to baseline. |
| P1 / Route | Sampled Internet link and default cellular route checks. |
| Release | Successful client releases over clients opened. |

A dash indicates a skipped step. A question mark means unknown. Exit 0 means the dummy profile passed verification and the cleanup checks. Exit 1 indicates a preflight refusal. Exit 2 means creation was rejected and both lists were unchanged. Exit 3 indicates cleanup passed but IPv4 or label readback did not. Exit 4 indicates an uncertain profile, primary data, route or release result. Exit 10, 11 or 15 indicates a loader or report problem.

## Scope and privacy

The [implementation](src/secondary.c) requires the earlier twelve type 1 indices by count and compares the actual sets within the run. It only accepts one new type 1 index outside both baseline lists for that family. A timed-out allocation is never retried or followed by a guessed deletion. The app wipes its raw reply buffers. The report contains status and numeric diagnostics. No returned APNs, profile names, IP addresses or raw replies are logged or uploaded. See [design and limitations](../analysis.md#probe-030-design).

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

Only 0.30 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples, Only and Check are regression targets for 0.3 through 0.29.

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

[0.30 app tests](tests/test_secondary.py) simulate successful and failed temporary profile operations, including lost replies and ownership changes. The [codec checks](tests/test_idl.py) use the RM-892 ARM encoder. The [activation replay](tests/test_activation.py) also tests different network arrays and the effect of one additional type 1 match.
