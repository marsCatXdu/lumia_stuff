# Lumia QMI Probe 0.31

**Optional paired profile test on a spare Lumia 925 RM-892 with Windows Phone 8.1.** This unsigned ARM build has only run in emulation. It requests two nonpersistent IPv4 modem profiles for the `ims` APN and tries to remove both. **Mobile data may drop and either profile may remain after a failure or interruption.** Skip this test if you depend on the phone for service.

The [0.30 handset result](../analysis.md#probe-030-on-the-rm-892) showed the modem could retain a separate label on a new 3GPP2 profile with a dummy APN. The next question is whether the modem can show both required profiles together with the real APN. This version sends no data session Start or Stop, profile Modify, Windows configuration change, IMS registration or call request. The [Windows experiments](../analysis.md#saving-a-cellular-connection-in-windows) run in the VM only.

## Run once

1. Close 0.30. Extract the ZIP on the PC, connect the unlocked phone by USB and choose **Update** in the same deployment tool. Select the intact `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep the previous package and note the error.
2. Use home LTE with Wi-Fi off, no call and no dependent data sessions. Keep the SIM and APN settings unchanged. Verify that a fresh page loads over mobile data.
3. Check the prompt says **Two IMS profiles 0.31**. Cancel or Back exits before modem access. If you accept the risks, tap **Start** once. Keep the phone unlocked and the app in front until the result appears. It may return quickly. Allow several minutes for a slow modem.
4. Capture only the result screen. Check a fresh page over LTE again. No carrier, device identifiers, addresses, profile names or logs are needed.

**If you see CHECK CLEANUP or Exit 4, get no result or lose service, stop.** Do not repeat the test or remove entries manually. Keep any result screen. If data stays down after the app finishes, restart the spare phone and check ordinary service. A restart cannot verify profile removal.

## Reading the result

| Display | Meaning |
|---|---|
| Gate | Last stage reached. OK means the paired check passed. |
| Read 17/17 | Five 3GPP and twelve 3GPP2 profiles checked on each channel before creation. An existing `ims` APN in either family blocks creation. |
| 3GPP / 3GPP2 | Create results for A and B respectively. A dash means no result. Q is a modem error and T is a transport error. |
| 1.16 and 4.19 A/B | Label, exact APN, IPv4 and relevant flags for A and B. If B was never created, A refers to the earlier individual check. |
| Drop B / A | Removal results in reverse order. A successful reply alone cannot prove cleanup. |
| Lists | Both sets of profile indices compared with each channel's initial inventory. The app does not compare every field on the original profiles. |
| P1 / Route | Ordinary profile and Windows default route checks. Neither proves browsing works. |
| Release | Number of successful client releases and total opens. |

**Exit 0** means both channels verified the pair and the final checks passed. **1** means no creation was attempted. **2** indicates a rejected creation with restored lists. **3** means the paired test was incomplete despite cleanup. **4** flags uncertain cleanup, client release or ordinary service state.

The [app](src/paired.c) sends mutations only through 1.16. Creation and deletion are separate operations. It never guesses an index after a timeout. It wipes raw replies and records only diagnostic codes and counts. See the [test criteria](../analysis.md#probe-031-design) for the limits of this evidence.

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

Only 0.31 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls, Fields, Watch, Compare, Startup, Fallback, Links, Transport, Active, Trial, Embedded, IPv4, Samples, Only, Check and Secondary are regression targets for 0.3 through 0.30.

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
