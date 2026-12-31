# Lumia QMI Probe 0.14

The [0.13 run](../analysis.md#probe-013-on-the-rm-892) showed two distinct errors. Windows rejected the voice switch as unsupported. The separate IMS status request returned 0x80004005. In [ARM emulation](../analysis.md#why-did-windows-return-0x80004005-for-ims-status), the 925's status handler produces that error if it cannot find an ISIM application. This build checks whether Windows and the modem report one on slot zero.

**Unsigned WP8.1 ARM development build.** Tested in emulation only. The probe reads status and writes a local report. It cannot enable VoLTE. Keep the current SIM and both APNs unchanged.

## Run

1. Close 0.13 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB.
2. Choose **Update** in the same deployment tool and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.13 installed and record the error.
3. With Wi-Fi off and mobile data on, load a fresh page over LTE. Launch the probe once and capture the entire result dialog. Partial results are useful. No report export is needed.

## Read the screen

Compare **Win** and **QMI**. USIM is the cellular subscriber application. ISIM is the separate IMS application. Check that both rows show USIM before interpreting a negative ISIM result. If both show USIM 1 and ISIM 0 alongside IMS E80004005, the result fits the factory driver's failed lookup. If QMI alone sees ISIM, the Windows application list needs investigation. If both see it, look for another cause of the generic failure.

| Row | Meaning |
|---|---|
| RIL, Radio | Windows radio proxy initialization and equipment-state control. |
| Card, Apps | Windows card query and number of application records in slot zero. |
| Win, QMI | Presence of each type. 1 means present and 0 means absent in the returned list. An empty list or unknown type cannot establish absence. |
| IMS, Mask | Windows IMS status and its available-services mask when valid. SMS contributes 1 and voice contributes 2. |
| UIM, Apps | Direct modem endpoint, result and application count for slot zero. |
| Ready U/I | At least one USIM or ISIM respectively reported ready. An absent type has no readiness value. Readiness cannot establish IMS registration. |
| WMS | Endpoint and result of messaging status GET 0x48. |
| IMSA | Endpoint and results of registration GET 0x20 and service GET 0x21. |
| Reg, Voice | Legacy registered flag / registration state, then voice-service status / radio access type. Each field is independent. |
| Close, Exit | Windows shutdown and overall probe status. QMI client release failures also cause a partial result. |

`W` means a loader error in decimal. `H` marks initialization or close errors, `S` a rejected submission and `E` a returned error. These last three show eight hexadecimal digits. `timeout` means no usable callback arrived in time. `bad N` means an unexpected callback of N bytes. QMI uses `Q` for service errors, `T` for transport errors and `bad` for unusable replies. Q and T codes are decimal.

A dash means no result and a question mark means unknown. Exit 0 means the reads and cleanup succeeded. Exit 1 indicates partial results. Codes 10 and 11 mean QCCI load and export failures. Exit 15 reports a local file failure after otherwise successful reads.

## Implementation and privacy

[radio.c](src/radio.c) requests equipment state, card info and IMS status from the system radio proxy. No notifications are requested. A timeout ends the Windows sequence. The four empty-body QMI reads run independently. [card.c](src/card.c) checks record sizes and validity fields before exposing counts and flags. The raw OS reply can include card identifiers. The app skips those fields and keeps no identifiers, app names, PIN information or raw replies. It clears its QMI buffer after each read. It makes no card-file, authentication, profile edit, activation, registration or call request and has no upload path.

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

Only 0.14 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory and Radio are regression targets for 0.3 through 0.13.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [Current app tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.
