# Lumia QMI Probe 0.33

**Can a socket select a second cellular interface after Windows has bound a local port?** The [0.32 handset result](../analysis.md#probe-032-on-the-rm-892) confirmed an ordinary LTE address and three idle stacks. Both socket options returned an ambiguous E13. The [0.33 changes](../analysis.md#probe-033-design) distinguish setter errors, getter errors, byte order and deferred validation.

This unsigned ARM build has only run in emulation. It reads WDS status and Windows network tables. It briefly binds UDP ports to the primary IPv4 address and to the wildcard address (all local IPv4 interfaces). There is no peer, send or receive operation. It skips the private WWAN device handle. No profile, route, service, connection or call changes are requested.

## Run once

1. Close 0.32. Extract the ZIP on the PC, connect the unlocked phone by USB and choose **Update** in the same deployment tool. Select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep the previous package and note the error.
2. Use a spare Lumia 925 RM-892 with Wi-Fi off and no call in progress. Verify that a fresh page loads over LTE. Keep the SIM and APN settings unchanged.
3. Check the prompt says **Local socket check 0.33**. Back or Cancel exits before modem access. Tap **Start** once and keep the app in front. A quick return is normal.
4. Share just the result screen. No logs, addresses or carrier details are needed.

## Reading the result

| Field | Meaning |
|---|---|
| WDS / P1 | Modem runtime read on 4.19 and an exact address match to the ordinary Windows IPv4 default. |
| IP / Pairs | IP Helper snapshot status and total/idle cellular pairs. |
| v4 / Map/up | IPv4 table status, number of matches on the same layer as P1 and number connected. I1 means the idle candidate has an IPv4 row. I0 means it is absent. |
| Pre / Bind / Post | Set and read an interface index before binding. Bind a local port. Read the same option again without setting it. |
| P1 / Idle | First socket uses the ordinary address. Second uses a wildcard bind with the idle index selected. The bind itself does not confirm which interface would carry a packet. |
| Bind first | Wildcard bind result on a third socket before any interface selection. |
| P1/I/P1 | Set and read P1, then the idle interface, then P1 again on that third socket. |
| Close / Rel | Local cleanup and WDS clients released/opened. |

**N** matches the index in network byte order. **H** matches host order. **B** matches both. **Z** is zero and **X** is a different value. **L** gives an unexpected length. **O**, **S** and **G** identify socket open, set and get errors. **E**, **Q** and **T** denote local, modem and transport errors. A dash means unavailable.

**Exit 0** requires post-bind matches, consistent switching and four IPv4 rows with only P1 connected. A pre-bind zero or getter error can coexist with a pass. **1** means missing P1 or Windows evidence. **2** means incomplete socket checks or no eligible spare. **3** means sockets passed but IPv4 mapping was incomplete. **4** means a release or close failed. **10/11** indicate a QMI loader or export error.

An idle IPv4 row can exist without an address. Even a complete pass leaves Windows session activation, actual packet routing, IMS proxy discovery and registration open.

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

Only 0.33 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples, Only, Check, Secondary, Paired and HostPath are regression targets for 0.3 through 0.32.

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
