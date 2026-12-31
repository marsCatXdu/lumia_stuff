# Lumia QMI Probe 0.16

[0.15](../analysis.md#probe-015-on-the-rm-892) confirmed that the RM-892's Windows radio driver, QMI client and radio proxy match the 925 SG reference. In an [offline test](../analysis.md#outgoing-voice-from-windows-to-qmi) the old QMI client encoded a synthetic 1520 LTE voice request. Does the modem advertise the service-selection and audio fields that the 1520 uses?

**Unsigned WP8.1 ARM development build.** This read-only diagnostic also compares the modem image and checks a public revision marker. It cannot place a call, enable VoLTE or determine IMS registration. Tested in ARM emulation.

## Run

1. Close 0.15 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB.
2. Choose **Update** in the tool that installed 0.15 and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.15 installed and record the error.
3. With the same SIM and normal LTE service, run once while idle. Leave the APNs and network settings alone. Allow time for the file check and capture the whole dialog. No call or log export is needed.

## Read the screen

| Row | Interpretation |
|---|---|
| 925 SG modem | `same` or `diff` for the SHA-256 of the modem file on disk. An error leaves the comparison unknown. |
| DMS, Rev 14.15.000 | Revision GET and whether the response includes the exact decimal marker seen in the 925 SG image. The displayed version is the search term. A zero only means the marker was absent. |
| VOICE, TTY | Configuration GET. 1 means the modem included the TTY field and 0 means it omitted it. The actual TTY value is discarded. |
| Fields 41, T/D | Whether the request mask for configuration declares TTY and domain selection. The 925 previously answered TTY and rejected the domain selector. |
| Fields 2F, Info | Whether the response mask declares the list field the phone returned in 0.15. |
| Fields 20 | Result of the **metadata query** about outgoing voice. |
| Type, Service | Advertised call-type and service-selection fields. The 1520 used service value 6 for LTE in the simulated IMS case. |
| Audio, Video | Advertised media attributes. The 1520 example needed audio only. |
| Rel, Exit | Release results for DMS and VOICE, then overall exit code. |

For each mask, 1 means set and 0 means explicitly clear. A missing or short mask leaves uncovered bits at `?`. The query cannot establish which values the modem accepts. Check the TTY and list controls before interpreting a negative result. If all three metadata queries fail, a supported-field inventory is unavailable.

`W` marks decimal system errors and `H` hexadecimal hash-provider errors. QMI codes use `Q` for modem errors and `T` for transport errors in decimal. A dash means no result and `bad` marks an unusable reply. Exit 0 means completed checks. Exit 1 indicates partial results, which are still useful. Codes 10 and 11 mean QCCI load and export failures. Exit 15 means a local file error after otherwise successful checks.

## Implementation and privacy

[compare_driver.c](src/compare_driver.c) reads only the system file `qcdsp28960.mbn` for the comparison, using a 40 MiB limit and Windows SHA-256. The expected digest comes from the [survey](../results/sha256.csv). The reference file is 32,980,044 bytes. [fields.c](src/fields.c) compares the marker locally. The written report contains status codes, comparison flags and supported-field bits. It excludes revision strings, file contents, hashes and identifiers. No data is uploaded.

The QMI client makes up to five requests. Their command IDs in order are DMS 0x23, VOICE 0x41, then VOICE 0x1F three times. The latter carry subjects 0x41, 0x2F and 0x20. **The app never sends the VOICE 0x20 command.** The Windows RIL and the simulated outgoing call adapter are absent from this build. No SIM access, bearer activation, profile changes or network registration are requested.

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

Only 0.16 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio, Card and Calls are regression targets for 0.3 through 0.15.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.

[Outgoing call tests](tests/test_outgoing.py) run the proxy and both radio drivers in isolated VMs. They compare the old and new request bodies, exercise a fixed offline translation and validate the 0x1F query format. [0.16 tests](tests/test_fields.py) check the compiled app and standalone utility against malformed replies, omitted fields, explicit zeros and a simulated QMI transport using the real 925 client. No modem image is needed to build or run the tests.
