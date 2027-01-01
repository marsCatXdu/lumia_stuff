# Lumia QMI Probe 0.41

**Development stopped at 0.41.** We could open a separate IPv4 session on the Lumia 925, but IMS registration, cellular voice service and two-way LTE audio remain unverified. No handset result was reported for 0.41. See the [project status](../README.md) and [test history](../history.md).

This unsigned experimental app for the Lumia 925 RM-892 (Windows Phone 8.1 ARM) can ask the modem to turn off IMS test mode. [0.40 stopped before sending a change](../analysis.md#probe-040-on-the-rm-892). If those conditions recur, 0.41 offers a separate **Try once** option. [Design and limits](../analysis.md#probe-041-design).

## Run once

1. Use an idle spare phone on LTE with Wi-Fi off. Extract the ZIP and use **Update** over USB. The optional [update.cmd](update.cmd) needs the WP8.1 SDK. Keep the existing installation and local data.
2. Tap **Check**. This reads radio state. **Cancel** in the second dialog shows the readings without requesting a change.
3. At **Confirm IMS change**, select **Try once** only if you accept that the original value is unknown and **there is no verified undo**. The change may persist after reboot, affect calls or SMS, or result in roaming charges. If the app instead reads a known 1, the existing **Register** option is available under its usual checks. Neither option places a call or sends a text.
4. Keep the app open for about 30 seconds. A modem rejection can return much sooner. The result screen contains the status codes explained below.

**After Try once.** An attempt is recorded before it is sent. Reopen with **Check** if interrupted. No retry or restore is available when the original value was unknown. Never clear app data or uninstall to retry. Doing so loses the record without undoing a modem change.

**Known original only.** After **Register** with an original 1, a saved acknowledgement and a current 0, a later check may offer **Restore** on the same test phone and SIM. It can stop IMS. Restoration is not guaranteed.

## Read the screen

| Field | Interpretation |
|---|---|
| IMS registered | The last usable registration response reports registration. |
| IMS + cell voice | That registration sample also has full voice service on WWAN. Call setup and audio are untested. |
| IMS unknown | The registration response is unavailable or inconclusive. |
| Test | Test mode 1 blocks registration. Value 0 disables test mode. W marks a Windows item 7 value after a direct Q3. Q3/F means both reads failed. Q3/? means the fallback was inconclusive. |
| Gate / No set | Prior ? means the original value was unknown. No set means no modem change request was sent. |
| Set 0 / Set 1 | Registration trigger or manual restoration. OK means the modem acknowledged the change. Q3 is a modem internal error. T indicates a transport error. X is an optional settings detail. |
| IMSA / After | Registration and service query results before and after the attempt. |
| Reg / Err | Legacy Boolean and extended state. State 0 is unregistered, 1 registering, 2 registered, 3 limited. Err retains the latest nonzero numeric registration error during observation if present. |
| Voice / RAT | Full voice service is 2. WWAN is 1. |
| Domain / IMS / R | NAS voice domain, LTE IMS support flag and roaming indicator. Domain 1 means IMS and 3 means 3GPP. These fields cannot confirm registration. |
| Reads / Seen / Rel | Post-request observation pairs, any registered sample and any registered sample with full cellular voice, then released and opened client counts. |
| ? / - | Unknown / skipped. |

Exit 0 indicates reported registration. Exit 1 indicates a read-only result or a stopped attempt. Exit 2 is an explicit modem rejection. Exit 3 means the change was acknowledged without confirmed registration. Exit 4 indicates uncertainty or incomplete cleanup. Exit 5 confirms a restored test-mode reading of 1. Exits 10 and 11 indicate a missing library or export. Exit 15 indicates a missing report. Do not redial or repeat the change after a failure.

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

Only 0.41 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples, Only, Check, Secondary, Paired, HostPath, SocketOrder, Managed, CallWatch, LteTrial, International, Keypad, LastCall and ReadMode are regression targets for 0.3 through 0.40.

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

[0.31 app tests](tests/test_paired.py) check coexistence and cleanup, including identical numeric indices in different families, changing labels, partial failures and lost replies. [Windows save tests](tests/test_cm_save.py) cover provisioning, a name collision, RPC dispatch and the service storage branch with mocked I/O. The driver replay takes the staged synthetic pair and checks both successful and failed lookups.

[0.32 tests](tests/test_host_path.py) check the ARM app with synthetic Windows tables, mismatched addresses, denied access, ambiguous interfaces, failed cleanup and per-socket errors. [List replay](tests/test_wwan_list.py) passes a synthetic inventory through the stock driver and provider. [Adapter tests](tests/test_adapter_slots.py) track the driver's two startup allocations into later LTE profile lookups. These tests use memory-only guest I/O.

[0.33 tests](tests/test_socket_order.py) reproduce 0.32 under several simulated readback formats and exercise the bind order, interface changes, IPv4 matching, partial failures and cleanup. The [driver open replay](tests/test_wwan_open.py) models two process identities and feeds the driver's return value into the factory Windows error converter. The [IPv4 tests](tests/test_ip_interface.py) execute the WP8.1 IP Helper row builder and pass its synthetic rows to the ARM app.

[0.34 tests](tests/test_managed.py) cover consent, candidate identity, a simulated acquisition, address and bind checks, denied access, lost replies, a changed record and a retained link. The factory path compares the generated configuration to the ARM cellular initializer and checks both profile indices in the proposed activation. [Client replay](tests/test_cm_save.py) checks add, delete and pending timeout behavior with simulated RPC and storage.

[0.35 tests](tests/test_call_watch.py) check outgoing call records, early failure, missed samples, mixed calls, malformed lists and cleanup. The factory path includes a synthetic incoming status indication through the original QCCI client, plus independent decoding of both event and response records. [UI tests](tests/test_call_handoff.py) check the Ready and Results controls between polls.

[0.36 tests](tests/test_lte_trial.py) exercise the ARM picker and confirmation screens, home-network check, call and End control, identity changes and lost replies. The factory tests compare both radio codecs with the synthetic call fixtures and run the 925 client with all real device access replaced by in-memory test doubles.

[0.37 tests](tests/test_destinations.py) compare the confirmation and dial payload at variable lengths, test formatting and invalid inputs, check privacy and call controls, and exercise both factory codecs and intercepted QCCI transport.

[0.38 tests](tests/test_roaming.py) run the touch handlers, graphics calls, confirmation and radio worker under ARM emulation. All user input, window events and network responses are synthetic.

[0.39 tests](tests/test_call_record.py) check recovery from the previous ARM build, partial and covered results, consent, failure to save and both factory codecs with explicit IP voice. The timer replay also checks which setup transitions can produce the same retained result.

[0.40 and 0.41 tests](tests/test_ims_registration.py) run the staged confirmation and both workers in ARM emulation, compare the two factory drivers and check the original 925 QMI client at a simulated transport boundary. No radio or SIM is required.
