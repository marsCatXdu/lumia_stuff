# Lumia QMI Probe 0.38

**Live, manually confirmed LTE call test on a spare Lumia 925 RM-892.** The [stock dialer attempt](../analysis.md#probe-035-on-the-rm-892) never rang the second handset. This version asks the modem for LTE service and bidirectional audio on one ordinary outgoing call. It does not provision IMS, change an APN, establish registration or guarantee which service the modem uses.

**This is an unsigned WP8.1 ARM experiment tested only in emulation.** The call can incur charges, including roaming, international calls and voicemail. The usual Phone screen, hang-up controls and audio routing may be absent. Keep both handsets available. The app attempts to end an active, verified call after about 15 seconds. Suspension, an uncertain call ID or a lost reply can prevent this. Closing the app does not end a call.

## One manual attempt

1. Use a spare 925 registered on LTE with Wi-Fi off and no other call. Keep your own second phone beside you. The test permits roaming. Check your rates first. It does not require or enable a data roaming switch.
2. Close the old probe. Extract the ZIP on the PC. Choose **Update** in your USB deployment tool and select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) needs the WP8.1 SDK.
3. Use the keypad directly. Enter **+** followed by the country code and the rest of the international number. Tap **review** and verify every digit before pressing **Call**. Cancel exits without dialing. The app accepts 7 to 15 digits. It adds no prefix. After an extra digit, tap **delete** and recheck. Avoid `00`, optional `(0)`, extensions and service or emergency numbers. **People** is optional. It requires a contact with a single number. The keypad avoids the switch that preceded the [0.37 exit](../analysis.md#probe-037-on-the-rm-892).
4. Stay in the app. If the other phone rings, answer briefly, check both audio directions and hang up. **End** requests a stop and can show results. If needed, decline or hang up from the second phone. Verify both phones are idle.
5. **CHECK CALL**, an interrupted run or a missing result means check the handsets immediately. End any remaining test call. Do not retry. Share only the final result, cropped to exclude any phone banner, and whether ringing, answer and audio worked. Keep the keypad, picker, confirmation and logs private. The app excludes numbers from reports. The operating system or network may still keep call records.

## Reading the screen

| Field | Meaning |
|---|---|
| R | 1 means roaming, 0 means home and ? means unknown. The indicator does not establish billing. |
| Gate / NAS / List | Last gate, serving system response and first call list response. A successful list read can still find the phone busy. |
| Dial / ID / ms / first Why | Single request result, usable call ID present, reply latency and optional immediate VOICE reason. ID is a boolean. |
| Setup / Alert / State/T/M | Origination or call control, alerting and the selected call state, type and mode. |
| IP+LTE / Talk | Any IP voice record on LTE and a conversation in that combination. |
| Talk / End / second Why | Any conversation, terminal state and optional reason matched to the call in a terminating record. |
| Stop / Idle | End response and whether the post-call check saw three consecutive empty lists. A dash means no End request. |
| Events / Bad / Mix | Valid notifications, failed or malformed reads or notifications, and ambiguous or unrelated observations. |
| Rel / Gap | Released and opened clients, then longest post-dial poll interval in milliseconds. |

**Exit 0** indicates observed IP voice conversation on LTE with the final checks passed. Audio needs human confirmation. **1** stops before dialing. **2** means modem rejection. **3** means no confirmed IP voice conversation on LTE. **4** means call state, identity or cleanup requires manual checking. **10/11/15** identify library, export or report errors. A question mark means unavailable. Q is a modem error and T is a transport error. See the [design and limitations](../analysis.md#probe-038-design).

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

Only 0.38 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples, Only, Check, Secondary, Paired, HostPath, SocketOrder, Managed, CallWatch, LteTrial and International are regression targets for 0.3 through 0.37.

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
