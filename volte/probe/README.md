# Lumia QMI Probe 0.17

Does the Lumia 925 modem ask Windows for an IMS data connection when an IMS data connection manager (DCM) appears? [0.16](../analysis.md#probe-016-on-the-rm-892) confirmed the modem file and left support for the outgoing voice fields unresolved.

**Optional active test for an idle RM-892 on WP8.1.** Starting the test temporarily advertises a local service. A modem request can time out or retry because the probe never sends a QMI reply. Skip the test if you need the phone for calls or uninterrupted service. The unsigned ARM app has been tested in emulation. It cannot enable VoLTE.

## Run once

1. Close 0.16 and leave it installed. Extract the ZIP on the PC, keep the APPX intact and connect the unlocked phone by USB. Choose **Update** with the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.16 installed and record the error.
2. Use the same SIM with working LTE data and Wi-Fi off. Leave APNs and radio settings unchanged. **Cancel** or Back exits without opening IPC. Choose **Start** only if you accept the risk of a brief interruption. Keep the phone awake and the app in front. The screen may be blank during the eight-second wait. Do not place a call.
3. Capture the whole result dialog. For an attempted publication, check **Withdraw OK**, **Close OK** and **DCM after 0**. If cleanup fails, the app is interrupted after Start or the final state is unknown, stop and restart the phone normally before further use. Do not repeat the test. If the app reports **Skipped publication**, it never tried to add the service.

## Read the result

| Screen | Meaning |
|---|---|
| IMSA 1, Node 0 | One v1 IMS status provider is expected at the node seen in 0.8. This is a directory check. Registration status remains unknown. |
| DCM before 0 | No existing DCM provider appeared at any version. The app checks twice before advertising. |
| Publish OK, During 1, Node 1 | Windows listed a single local v1 provider. Remote visibility is unconfirmed. |
| Wait idle | No packet observed during this window. The modem might look only at startup or require other conditions. |
| Wait data, Read OK | The first packet had consistent IPC and QMI lengths. A late completion or failed read is inconclusive. |
| Peer0 1, Req 1, Msg dec 32, PDP 1 | The header matches a node-zero DCM activation request. It says nothing about the APN, whether the request succeeded, IMS registration or calls. |
| PDP 0 or ? | Zero means another node-zero request was first. A question mark means no qualifying header was observed. |
| Withdraw, Close, DCM after | Results of removal on the same port, port close and a fresh lookup. A dash means skipped, and a question mark means unknown. |

Error shows the first recorded Windows or validation error in decimal. Exit 0 means the observation finished with successful cleanup. Exit 1 means a skipped or incomplete experiment. Exit 15 means a local log file could not be opened after otherwise successful checks. No log export is needed.

## Scope and privacy

[watch.c](src/watch.c) issues IPC directory and notification operations, then reads at most one packet addressed to its own port. It checks framing and header fields only. It sends no application messages. It makes no requests for data activation, calls, SIM access, profile changes, provisioning or IMS registration. The app omits the radio DLLs, QMI client and connection manager. It keeps the packet in memory only and clears the completed read buffer. The local report excludes raw packets, subscriber information, addresses, ports and transaction numbers. Nothing is uploaded.

See the [evidence and limits](../analysis.md#does-the-modem-ask-windows-for-an-ims-connection). The eight seconds bound the intended observation window. Windows scheduling, suspension or a stalled driver can delay withdrawal.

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

Only 0.17 is packaged. This version requires consent through its phone UI and has no standalone target. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card, Calls and Fields are regression targets for 0.3 through 0.16.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.

[0.17 tests](tests/test_watch.py) check the consent dialog, directory guards, publication, cleanup, timeouts and header handling. The optional driver test exercises the stock RM-892 local name table, control records, data notification and packet read in a separate ARM VM.
