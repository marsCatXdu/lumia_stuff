# Lumia QMI Probe 0.15

[0.14 on the RM-892](../analysis.md#probe-014-on-the-rm-892) found a ready USIM and no ISIM. The 925 factory driver can reproduce the Windows error and the extra Windows record. In the [call type experiment](../analysis.md#how-do-the-drivers-classify-the-same-ip-call), it preserved a synthetic IP voice call internally but left the Windows type at ordinary voice.

This build checks which factory files match the phone and whether an independent call reader can get a reply from the modem. It also identifies the extra card record. **Unsigned WP8.1 ARM development build, tested in emulation. It cannot enable VoLTE.**

## Run

1. Close 0.14 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone by USB.
2. Choose **Update** in the deployment tool that installed 0.14 and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.14 installed and record the error.
3. Leave the same SIM and APNs in place. With the phone on LTE and **no call in progress**, run once and capture the entire dialog. No call, manual network change or log export is needed. Partial results are useful.

## Read the screen

| Row | Interpretation |
|---|---|
| RIL, Radio | Radio proxy initialization and equipment-state control |
| Card, Apps | Windows card read and number of records for slot zero |
| MF, USIM, ISIM | Presence flags for master file, subscriber application and IMS application. Expect 1, 1, 0 if the extra record is MF. |
| 925 SG WMRil | Radio driver compared with the [925 SG reference](../replay/inputs.json) |
| QCCI, Proxy | Qualcomm client and Windows radio proxy compared with that same build |
| VOICE, 2F | First usable endpoint and result of the modem call-list read |
| Calls, Talk | Total records and records in conversation state |
| IP, LTE | IP voice type count and LTE mode count. The counts can describe different calls. |
| IP+LTE, Talk | Records with both properties, then the subset in conversation state |
| Close, Rel, Exit | Windows shutdown, QMI release code and overall exit code |

`same` means a SHA-256 match for that file. `diff` means a different digest. The comparison covers files on disk only. A different version does not establish which features changed. A read error says nothing about whether two files match. No version negotiation runs on the phone.

`2F OK` with `Calls 0` means an explicitly empty list. `2F OK` with `Calls ?` means the modem omitted the optional list. Neither proves IMS registration or VoLTE capability. An idle read can only check access to the command. Even a nonzero final Talk count would still leave audio unverified.

`W` is a decimal system error. `H` is a hexadecimal initialization, cleanup or hash-provider error. `S` and `E` are hexadecimal submission and result errors. `Q` and `T` mark decimal modem and transport errors. A dash means no result, a question mark means unknown and `bad` marks an unusable reply. Exit 0 means completed checks, including possible differences. Exit 1 means partial results. Codes 10 and 11 mean QCCI load and export failures. Exit 15 means a local file error after otherwise successful reads.

## Implementation and privacy

[compare_driver.c](src/compare_driver.c) reads only the three named DLLs in the system directory, with a 4 MiB limit per file. It asks Windows [CNG](https://learn.microsoft.com/en-us/windows/win32/api/bcrypt/nf-bcrypt-bcryptcreatehash) to compute SHA-256. A missing provider or denied file yields an error. The probe never loads WMRil as executable code or calls its version command. It uses the system QCCI client and RIL proxy for their normal functions.

[radio.c](src/radio.c) requests equipment state, card info and a single empty-body VOICE v2 GET 0x2F. [card.c](src/card.c) checks the Windows record sizes and type validity. [calls.c](src/calls.c) validates the result and optional call array before publishing aggregate counts. It ignores numbers and names, checks duplicate call IDs within the reply and clears the QMI buffer after use. The local report contains diagnostic codes, counts and comparison flags. It excludes identifiers, hashes, file contents and raw replies. The app has no upload, dial, SIM authentication, profile edit, registration or activation path.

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

Only 0.15 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes, Profiles, Roles, Inventory, Radio and Card are regression targets for 0.3 through 0.14.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [Enumeration tests](tests/test_cellular.py) run the cellular caller, client and server in separate ARM VMs. [Inventory tests](tests/test_inventory.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.

[Radio driver tests](tests/test_dm.py) exercise the stock 925 cellular API, proxy and both models’ radio commands. [0.13 tests](tests/test_radio.py) cover the ARM dialog and standalone program, timeouts, callback routing, malformed replies, permission failures, independent switches and the four raw frames sent through the 925 QCCI library.

[ISIM tests](tests/test_isim.py) execute the 925 lookup and card serializer, model a failed lookup on the 1520 and validate the 925 card decoder. [0.14 tests](tests/test_card.py) check the ARM builds with modeled card snapshots, missing fields, invalid lengths, independent Windows and modem results and the stock 925 QCCI client.

[Application list tests](tests/test_app_list.py) execute the 925 factory card construction paths. [Call type tests](tests/test_call_type.py) compare the decoded QMI fields with each Windows call object. [Version tests](tests/test_interface.py) exercise the two driver selectors in private VMs. [0.15 tests](tests/test_calls.py) cover the ARM builds, file comparisons with a modeled Windows hash API backed by Python hashlib, malformed frames, multiple simultaneous calls, and the stock 925 QCCI transport with simulated replies.
