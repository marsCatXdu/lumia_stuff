# Lumia QMI Probe 0.9 for Windows Phone 8.1

[Version 0.8 on the RM-892](../analysis.md#probe-08-on-the-rm-892) got a handle for every name, even the dummy. This build checks whether the first selected entries differ. It also tests a direct lookup of each string as a Windows connection name.

**This unsigned development build does not enable VoLTE.** It uses read-only queries against Windows configuration and creates a local report. It never acquires a connection, edits a profile, invokes IMS provisioning, opens the modem driver, registers a service or places a call. The new build has been tested in ARM emulation only.

## Run

1. Close 0.8 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone over USB.
2. Choose **Update** in the deployment tool used for 0.8 and select `LumiaQmiProbe.appx`. With the WP8.1 SDK installed, [update.cmd](update.cmd) can do this through AppDeployCmd. If the update fails, keep 0.8 installed and record the error.
3. Turn Wi-Fi off. Leave mobile data on and wait for the usual LTE connection. Launch **Lumia QMI Probe** once. Capture the single results dialog. No call, APN edit, log extraction or additional software is needed.

## Read the screen

**First** is the first candidate Windows selects for each fixed string. **Direct** asks whether the same string resolves as a Windows connection name. Either lookup can succeed independently. An error in Direct does not invalidate First.

| Item | Meaning |
|---|---|
| Net, Net again | Two first-candidate lookups for `Internet` at opposite ends of the run. Check that they agree before comparing rows. |
| Dummy | Invented selector `IMS-probe.invalid-v4`. |
| IMS v4, IMS v6 | `IMS-ims-v4` and `IMS-ims-v6`, the [Mi 4 selectors](../analysis.md#what-happens-after-the-mi-4-servers-accept-a-request) for the test APN `ims`. |
| C1, W2, O3 | Cellular, Wi-Fi or other connection type. Numbers identify exact connection name and type pairs within this run. They have no meaning across runs. |
| * | Detail level 1 returned an error. The level 0 retry supplied the entry. |
| Default toggle, Default status | Default `ShowVoLTEToggle` and `VoLTEStatus` only. A missing path or value shows `absent`. Values beyond 0 or 1 show `other`. These are [inconclusive for registration](../analysis.md#what-the-volte-settings-mean). |
| E, R, F, D, X | Windows, requirements, first candidate, details or session close error followed by a decimal code. `E5` indicates denied access. A close failure stops further queries. |
| H13, V13, dash | Invalid handle, incompatible details record, or skipped lookup. |

If the **First** column reads `C1` throughout, all candidates have the same cellular name and type, including the dummy. This is consistent with fallback. A different number on an IMS row warrants checking the matching policy. Neither result proves a particular APN, active bearer or VoLTE capability.

Exit 0 means all five first selections returned usable details and the sessions closed. Direct lookups and default settings can independently be unavailable. Exit 1 means incomplete first checks. Exit 15 means the report could not be opened after otherwise successful checks.

## Implementation and privacy

[The worker](src/routes.c) resolves eight functions in the system copy of `CmNet.dll`. Each selection starts a fresh session with the [stock 925 helper's criteria](../analysis.md#testing-the-windows-prerequisites). The app asks for details **before** acquiring anything. The factory helper does so after acquisition. The service may reject this earlier request.

The comparison requires version 4, a returned length between 808 and 1,000 bytes, a nonempty name terminated within 64 UTF-16 units, and a nonzero type GUID. It rejects long names instead of matching prefixes. The temporary records and comparison keys are cleared. The app reads only two DWORDs in the default CellUX key. It never enumerates per-subscriber settings or requests connection configuration.

The screen, local report and debugger output omit connection names, handles, GUIDs, credentials, SIM identifiers and raw records. The app stores numeric results in a new `LumiaQmiProbe-xxxxxxxx.txt` in LocalState, with a temporary-folder fallback. Older reports are left in place. Nothing is uploaded.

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

Only 0.9 is packaged. The standalone utility runs on ARM. Legacy, Status, Controls, Events, Catalog and Host are regression targets for 0.3 through 0.8.

[App tests](tests/test_routes.py) simulate reused handles, different handles for the same entry, failed lookups, changed controls, invalid records and default settings errors. [Factory helper tests](tests/test_selection.py) check the record layout and calls into Connection Manager. Separate [provisioning](tests/test_provision.py) and [host transport](tests/test_callbacks.py) experiments run in isolated VMs. The app and source distribution exclude all factory binaries and handset reports.
