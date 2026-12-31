# Lumia QMI Probe 0.22

**Read-only link diagnostic for WP8.1 Lumia 925 RM-892.** [0.21](../analysis.md#probe-021-on-the-rm-892) rejected three targets in its own endpoint filter. This version checks the four transport and instance pairs used by the Singapore 925 client for the [four broadband adapters](../analysis.md#four-broadband-adapters-on-the-rm-892). It also checks whether the active cellular rows in Windows are directly layered.

This unsigned ARM app has been tested in emulation only. It cannot enable VoLTE. It never starts, stops or binds a data session, subscribes to events, changes a profile or route, initiates IMS registration or places a call.

## Run once

1. Close 0.21 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.21 installed and note the error.
2. Keep the same SIM and APNs. With Wi-Fi off and no active call, load a fresh page over LTE. Switch directly to 0.22 and select **Start** once. Back or Cancel exits before any checks.
3. Capture the full result screen. Mention if the page failed to load. No identifiers or extra logs are needed. The check can finish quickly.

## Read the result

| Row | Meaning |
|---|---|
| Cell up/all | Windows cellular rows operationally up, then all visible cellular rows. Multiple rows may represent layers of one connection. |
| HW, Filter | Cellular rows carrying the hardware or filter flag, counted independently across all rows. |
| Stack up/all | Direct cellular layer pairs with both ends up, then all direct cellular layer pairs. |
| Default v4/v6 | Up cellular rows with at least one unexpired non-loopback /0 route, counted once per family. |
| QMUX, WDS | Unique target pairs with expected version, then all WDS service entries. Missing, duplicate and unexpected mappings are skipped. |
| 1.16, 2.17, 3.18, 4.19 | Transport and instance. L1 disconnected, L2 connected, L3 suspended, L4 authenticating. The next code is the runtime settings reply. |
| P, F, I | 3GPP profile slot, IP family and IM CN flag when supplied. A question mark means unavailable. These fields cannot establish IMS registration. |
| Rel, Exit | `OK` means every opened client released. Failed release shows instance and error. A dash means the step was skipped. |

`Q` indicates a QMI rejection, `T` a transport error, `bad` a malformed reply and `E` a Windows error. Exit 0 means all three Windows queries and four modem comparisons completed, possibly with QMI rejections. Exit 1 means incomplete coverage, a failed Windows query or a failed release. Exit 10 or 11 indicates a QCCI library problem, 12 an unavailable or incomplete endpoint list, and 15 an unavailable log after otherwise complete checks.

An L2 with P1 would show a client reporting a connection on the previously observed default profile. Even four L1 results can coexist with working data. A Windows route cannot identify which modem client owns a connection. See [the experiment](../analysis.md#probe-022-design) for interpretation.

## Scope and privacy

[Windows](src/iptable.c) uses IP Helper for aggregate counts. No interface names, addresses or route identifiers are saved. [The modem reader](src/links.c) uses only WDS 0x22 and 0x2D. It requests profile number, IP family and IM CN flag, omitting APN names, addresses and authentication fields. The app clears its reply buffer after each request. Only numeric results and diagnostic labels are logged locally. Nothing is uploaded.

The app queries one unique target at a time and releases it before continuing. Open errors and explicit QMI rejections allow the next comparison. A transport error, malformed reply or release failure stops the remaining reads. No connection is acquired or retried.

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

Only 0.22 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback and Links are regression targets for 0.3 through 0.21.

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
