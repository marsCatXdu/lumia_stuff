# Lumia QMI Probe 0.13

The [factory 925 radio driver](../analysis.md#can-the-factory-radio-driver-handle-the-voice-switch) rejects the IMS voice setting in emulation. This version checks whether the installed Windows stack behaves the same way. The four direct QMI reads run even if Windows denies access to its radio proxy.

**Unsigned WP8.1 ARM development build.** Tested in emulation only. The probe reads settings and writes its own local report. It cannot enable VoLTE. Leave both APNs unchanged.

## Run

1. Close 0.12 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB.
2. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.12 installed and record the error.
3. With Wi-Fi off and mobile data on, load a fresh page over LTE. Launch the probe once, wait for the result and capture the whole dialog. Keep partial results. No log export is needed.

## Read the screen

Start with **Radio** and **Voice 25**. A successful equipment read followed by `Voice 25 E81000005` and different SIP or SMS results would support the local driver restriction. A failed equipment read weakens this inference.

| Row | Meaning |
|---|---|
| RIL open, Radio | Initialization and an independent equipment-state request. Opening a proxy alone cannot establish access to a radio. |
| Voice 25, SIP 1, SMS 4 | Windows settings queries, numbered in decimal. The factory 925 accepts 1 and 4 for modem submission. The modem can still reject them. |
| IMS status, Switch, Mask | The voice setting and the available-services mask are separate outputs. A mask requires the validity bit. SMS contributes 1 and voice contributes 2. A mask of 1 reports SMS alone. |
| QMI IMS, Flag | Transport.instance and optional voice field of a successful QIPCALL reply. |
| 25/27/37 | Direct IMS reads for SIP, SMS and QIPCALL. These message IDs are hexadecimal. |
| WMS, 48 | Messaging endpoint and direct transport-layer status read. This checks the 925 driver's source for Windows IMS status. |
| Close, Rel | Windows shutdown and the two QMI client release codes in IMS/WMS order. |

`W` means a loader error in decimal. `H` marks an initialization or close error, `S` a rejected submission and `E` a returned error. These last three show eight hexadecimal digits. An `S` code by itself cannot establish that the driver handled the request. `timeout` means no usable callback arrived in time. `bad N` means an unexpected callback of N bytes. For QMI, `Q` marks a service error, `T` a transport error and `bad` a malformed reply. Q and T codes are decimal.

A dash means no result and a question mark means unknown. Zero is a valid switch value. Exit 0 means the requests and cleanup succeeded. Exit 1 indicates partial results. Codes 10 and 11 mean QCCI load and export failures. Exit 15 reports a local file failure after otherwise successful reads. None of these codes establishes that the phone can register or place a call.

## Implementation and privacy

[radio.c](src/radio.c) loads the system radio proxy and uses port 1, executor 0. It requests no notifications. The app submits one read at a time and uses separate static callback contexts. It retries only an immediate 0x81000050 on the equipment control, once. A timeout stops the Windows sequence. The worker budgets 100 sleeps per call and 240 total, each 25 ms. Time spent inside system calls is separate. Each QMI request has a two-second timeout.

The app keeps numeric outcomes, the switch, status mask and endpoint numbers. It discards the equipment payload, string fields and raw modem replies. It has no upload path, profile editor, registration request, call function or radio setter. The tests that exercise writes run only on synthetic data in isolated VMs.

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

The build uses Zig's Clang and LLD for Thumb-2. Both programs and the APPX are created in `build/`. Place `update.cmd` alongside the APPX if updating via the script. No OEM input is needed for building. For optional stock tests, use the [replay preparation step](../README.md#replay-the-arm-experiment) under `volte/` to populate `inputs/` once, then repeat the tests.

Only 0.13 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles and Inventory are regression targets for 0.3 through 0.12.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [Current app tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.
