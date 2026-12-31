# Lumia QMI Probe 0.11

For the Lumia 925 RM-892 on Windows Phone 8.1. [Probe 0.10](../analysis.md#probe-010-on-the-rm-892) found two populated profiles. Neither APN matched the exact string `ims`. This build compares them with the modem defaults, LTE attach and the first Windows Internet candidate.

**This unsigned development build does not enable VoLTE.** It reads settings and writes a local diagnostic report. It never modifies a profile, activates a bearer, places a call or changes Windows settings. Version 0.11 has been tested only in ARM emulation.

## Run

1. Close 0.10 and keep it installed. Extract the ZIP on the PC. Leave the APPX intact and connect the unlocked phone over USB.
2. Choose **Update** in the deployment tool that installed 0.10 and select `LumiaQmiProbe.appx`. The optional [update.cmd](update.cmd) requires the WP8.1 SDK. If deployment fails, keep 0.10 installed and record the error.
3. Turn Wi-Fi off. Confirm a fresh page loads on LTE with mobile data on. Launch **Lumia QMI Probe** once. Capture the one result dialog, including partial results. No log export or APN edit is needed.

## Read the screen

**Compare the A labels within one screenshot.** If P2 and Attach both say A2, their complete APN strings match ignoring ASCII case. The label has no meaning across runs. P1/P2 are modem slots and C1 identifies a Windows name and connection type. A1, P1 and C1 are independent numbers.

| Row | Meaning |
|---|---|
| WDS | Transport and instance of the opened Wireless Data Service endpoint. |
| Default slot | Modem's configured default 3GPP profile number for embedded data. This is the only direct slot selection result. |
| P1, P2 | Saved settings for the two fixed slots, with APN group and PDP type. |
| Default | APN group and PDP type from the separate 3GPP default settings read. |
| Attach, OTA | LTE attach APN group, IP type and whether an over-the-air attach was reported. A positive attach flag does not establish IMS registration. |
| P1 hint, P2 hint | `ims` is an exact match. `ims.*` means an initial `ims.` with a suffix. `mms` recognizes the same two forms for MMS. Other hints compare complete strings with [historical Singapore examples](../results/singapore.csv). `SG data`, `SG MMS`, `SG Ut` and `shared` describe example uses. Shared means data and MMS overlap. These clues cannot identify the subscriber's carrier or prove the slot's function. |
| Net | Windows first Internet candidate. C means cellular, W Wi-Fi, O other. An asterisk indicates the basic details level. Only a cellular entry confirmed by direct lookup is eligible for a configuration read. `Own` shows an incomplete or mismatched control. |
| ID | The selected entry's OEM ID matches a [data, IMS or Ut example](../analysis.md#which-modem-profile-corresponds-to-the-ims-id), is all zeros (`none`) or has another value. This describes the candidate, independent of current use. |
| Release, Exit | Client release status and overall result. Zero means success for that operation. |

`?` means unknown or absent. `empty` means a present, empty APN. `invalid` means the string cannot be compared reliably, including a possibly truncated Windows field. None of these count as matches. A dash means skipped.

For QMI, `OK` is a successful command, `Q` is a service error, `X` an extended profile error, `T` a transport error and `bad` an unusable response. For Windows, `D` is a details or configuration result, `E` a Windows error, `R` the requirements result, `F` a candidate error and `Close X` a close error. `H13` and `V13` flag invalid handles or records. Values are decimal.

Exit 0 requires five completed reads, a successful release and a valid Windows control and configuration read. Optional fields can still be missing. Exit 1 means partial results. Codes 10–13 indicate QCCI load, export, discovery and client-open failures respectively. Exit 15 indicates a report error after otherwise successful checks.

## Implementation and privacy

The [five WDS reads](../analysis.md#comparing-stored-settings-lte-attach-and-windows) use one client with a two-second timeout per read. The [Windows reader](src/routes.c) requests only the confirmed candidate's configuration. Both APIs can return records containing private fields. The app ignores unrelated fields, clears its reply and configuration buffers and erases the temporary comparison strings. It does not log raw responses, APN strings, names, GUIDs, account fields, subscriber identifiers or stable hashes.

The numeric results and category codes go to the debugger and a new `LumiaQmiProbe-xxxxxxxx.txt` in LocalState with a temporary-folder fallback. Nothing is uploaded. The hints can reveal similarities with public operator templates. Share only the diagnostic dialog if comfortable.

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

Only 0.11 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host, Routes and Profiles are regression targets for 0.3 through 0.10.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [Configuration tests](tests/test_config.py) check the provider layout and client wrapper. [The app tests](tests/test_roles.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.
