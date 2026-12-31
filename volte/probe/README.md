# Lumia QMI Probe 0.10 for Windows Phone 8.1

[Version 0.9](../analysis.md#probe-09-on-the-rm-892) selected the same Windows cellular entry for all four names. An [offline test of the stock 925 driver](../analysis.md#which-modem-profile-corresponds-to-the-ims-id) linked the IMS connection ID in three Singapore Lumia 1520 templates to 3GPP profile 2. This build tests whether the modem already has such a profile. Profile 1 is the data control.

**This unsigned development build does not enable VoLTE.** It performs read-only diagnostics and writes a local report. It never edits a profile, starts a data session, registers a service, places a call or changes a Windows setting. Version 0.10 has been tested only in emulation.

## Run

1. Close 0.9 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone over USB.
2. Choose **Update** in the deployment tool that installed 0.9 and select `LumiaQmiProbe.appx`. [update.cmd](update.cmd) is optional and requires the WP8.1 SDK. If the update fails, keep 0.9 installed and record the error.
3. Turn Wi-Fi off, leave mobile data on and wait for normal LTE service. Launch **Lumia QMI Probe** once. Capture the single result dialog. No call, APN edit or log export is needed.

## Read the screen

| Row | Meaning |
|---|---|
| WDS, List | Wireless Data Service transport and instance, then the result of listing 3GPP profiles. |
| Listed P1/P2 | Whether indices 1 and 2 appeared in the list. 1 means listed, 0 means absent from this response, ? means unknown. |
| P1, P2 | Each settings read runs independently of the list result. `APN=ims` checks a case-insensitive, exact match. `empty` is a present zero-length field, `?` is unknown. A longer or operator-specific APN gives `no`. |
| PDP, Disabled | Saved protocol type and APN disabled flag. 1 means disabled. 0 does not imply that the profile is active. |
| PCO/DHCP/IM | Stored flags for P-CSCF discovery through PCO or DHCP, then the IM CN flag. These do not report an assigned address or IMS registration. |
| CM Net/own | First Internet candidate and a direct lookup of the exact cellular name Windows returned. C1/C1 means the returned name and type match. C means cellular, W Wi-Fi, O other, and an asterisk means the basic detail level was used. Only a cellular name is looked up again. |
| Dummy | Direct lookup of the invented name. `D13003` means invalid connection and is expected here. |
| Release, Exit | WDS client release and overall status. A dash means skipped. |

`OK` means a successful command. `Q` is a modem service error, `X` on a QMI row is its extended profile error, `T` is a transport error and `bad` means an unusable response. Values are decimal. A profile missing from the list and rejected with extended code 5 would support an invalid profile number. A generic failure alone cannot settle that question.

For Windows rows, `D` is the details result, `E` a Windows error, `R` the requirements result, `F` a candidate error and `Close X` a session close error. `H13` and `V13` flag invalid handles and records.

Exit 0 requires a matching Windows cellular control, session cleanup, three successful WDS reads and a successful release. It does not require the dummy to fail or a particular APN value. Exit 1 means partial results. Codes 10–13 indicate QCCI load, export, discovery and client-open failures respectively. Exit 15 indicates a report error after otherwise successful checks.

## Implementation and privacy

[The Windows control](src/routes.c) uses the 0.9 selection criteria. It clears the temporary name and type records. It never requests the connection configuration or enumerates SIM-specific settings.

[The WDS code](src/profiles.c) uses a single client and [three fixed GET requests](../analysis.md#testing-the-two-modem-slots), each with a two-second QCCI timeout. It skips profile labels and all unrelated fields, including possible account fields. The app clears its reply buffer after each request, even on errors. It never logs raw replies, APN strings, connection names, usernames, credentials, subscriber identifiers or reusable hashes. Numeric results go to the debugger and a new `LumiaQmiProbe-xxxxxxxx.txt` report in LocalState with a temporary-folder fallback. Nothing is uploaded.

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

Only 0.10 is packaged. The separate standalone executable runs on ARM. Legacy, Status, Controls, Events, Catalog, Host and Routes are regression targets for 0.3 through 0.9.

For the cabinet test, install the native libarchive runtime and `python -m pip install libarchive-c==5.3` in the test environment. Without it the cabinet check is skipped. [Driver and carrier tests](tests/test_mapping.py) check the GUIDs and profile indices. [Encoder tests](tests/test_idl.py) check WDS request and response layouts. [The app tests](tests/test_profiles.py) use synthetic profiles, transport errors, access failures and the 925 client in a VM. The source and app exclude all factory binaries and handset reports.
