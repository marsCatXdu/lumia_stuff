# Lumia QMI Probe 0.23

**Read-only comparison for WP8.1 Lumia 925 RM-892.** [0.22](../analysis.md#probe-022-on-the-rm-892) found P1 connected on 4.19. This version finds the active channel again, checks for IMS proxy information and compares IMS and messaging status with an idle channel. It cannot enable VoLTE.

The unsigned ARM app ran on the RM-892. See the [0.23 result](../analysis.md#probe-023-on-the-rm-892) and [next milestone](../analysis.md#next-milestone-on-wp81). It never starts, stops or binds a session, changes settings, subscribes to events, registers with a network, sends a message or places a call.

## Run once

1. Close 0.22 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, leave 0.22 installed and note the error.
2. Keep the same SIM and APNs. With Wi-Fi off and no active call, load a fresh page over LTE. Switch directly to 0.23 and tap **Start** once. Keep the app open. Back or Cancel exits before any checks.
3. Capture the full result screen. Mention if the page did not load. A quick return is normal. No other logs or identifiers are needed.

## Read the result

| Row | Meaning |
|---|---|
| 16-19 | Initial WDS states in order. 1 disconnected, 2 connected, 3 suspended, 4 authenticating. The app skips the comparison unless one is connected and the other three are disconnected. |
| A and C | Active and idle control channels, printed as transport.instance. For the 0.22 layout these would be 4.19 and 1.16. |
| A, P, F, I, PCO | First active runtime reply, profile slot, IP family, IM CN and P-CSCF via PCO flag. |
| Proxy 4/6/N | Counts of IMS proxy IPv4, IPv6 and name entries. A question mark means unavailable. Zero means an empty list was returned. |
| A/C IMS | Registration manager and QIPCALL settings replies, then the VoLTE flag if returned. |
| A/C IMSA | Registration and service status replies. |
| A Reg, Voice | Legacy registration bit and registration status, then voice service status and access technology. |
| WMS A/C | Messaging transport registration field on each route, shown as R followed by its value if available. |
| End | `same` if the two WDS snapshots agree, `diff` for a detected change, `?` if incomplete and `-` if skipped. |
| Rel, Exit | Release result and overall completion code. Explicit QMI errors can appear with Exit 0. |

`Q` is a QMI rejection. `T` is a transport error. `bad` indicates a malformed reply. `E` is a lookup or open error. Exit 1 indicates an incomplete comparison or a change between checks. Exit 10 or 11 indicates a QCCI library problem, 12 an unavailable initial WDS list, and 15 a log creation problem after otherwise complete checks.

The comparison is sequential. Matching WDS snapshots cannot rule out a transient change or establish that the IMS services use separate backends. The proxy information describes only the sampled session. See [interpretation and limitations](../analysis.md#probe-023-design).

## Scope and privacy

[The WDS reader](src/links.c) requests link status and selected runtime fields. [The comparison](src/active.c) reads IMS 26/37, IMSA 20/21 and WMS 48 in hexadecimal. Each opened client is released before the next one. A transport error, malformed response or failed release stops the comparison. Explicit QMI rejections allow the next read.

The app keeps only numeric results and diagnostic labels in its local log. It discards proxy names, proxy addresses and other raw fields, clears the reply buffer after each request and never contacts a proxy. Nothing is uploaded.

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

Only 0.23 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links and Transport are regression targets for 0.3 through 0.22.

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
