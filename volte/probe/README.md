# Lumia QMI Probe 0.8 for Windows Phone 8.1

[Version 0.7](../analysis.md#probe-07-on-the-rm-892) saw IMS and IMSA on node 0 and no version-1 DCM or RTP entries. [An ARM replay](../analysis.md#what-happens-after-the-mi-4-servers-accept-a-request) identified two Windows connection names used by the Mi 4 kit when the APN is `ims`. This build tests the local interfaces that a Windows implementation would need.

**This unsigned development build does not enable VoLTE.** It selects candidate handles without acquiring a connection. It tests two IPC notifications on an unadvertised handle. It sends no modem requests, registers no server, changes no APNs and makes no calls. Its private Windows interfaces have been tested only in emulation.

## Run

1. Close 0.7 and leave it installed. Extract the ZIP on the PC. Keep the APPX intact. Connect the unlocked phone over USB.
2. Select **Update** in the same WP8.1 deployment tool used for 0.7. With the WP8.1 SDK installed, [update.cmd](update.cmd) does this through AppDeployCmd. If the update fails, keep 0.7 installed and record the error.
3. Leave the phone in its normal state with the radio on. Launch **Lumia QMI Probe** once and capture the single dialog. No call, web test, change to Wi-Fi or log extraction is needed.

## Read the screen

| Row | Meaning |
|---|---|
| IMSA, DCM and RTP | The IPC lookup accepts all versions. The first match shows major version and processor number. `+` means multiple entries. A dash means no entry was returned at that instant. IMSA is the control. |
| IPC open | Whether Windows allowed a new asynchronous, read/write IPC handle. The app never sends a packet through it. |
| Event wait, Data wait | `cancelled` means Windows accepted the request and confirmed cancellation. `ready` means it finished immediately or before cancellation completed. The app does not read an event or payload. `-` means skipped. |
| CM | Loading and initializing Windows Connection Manager. `E5` is access denied. `E127` can mean a missing export. |
| Internet, Dummy | Comparison names `Internet` and `IMS-probe.invalid-v4`. Internet is a trial name with no guaranteed match. A handle for Dummy would make fallback selection plausible. |
| IMS-ims-v4, IMS-ims-v6 | Windows candidate lookups for a literal `ims` APN. `handle` requires a zero result and a valid handle. `no handle` means zero without one. `C` gives the raw nonzero candidate result. |
| Errors | `E` is a Windows or local validation error. `E996` means a pending wait had no final result within the observation window. `R` is the session requirements result. `X` is the session close result. A session setup or cleanup failure skips later names. |

Exit 0 means the control was visible, both waits finished and the probe issued all candidate queries with successful session setup and cleanup. A nonzero candidate result is still a completed query. Exit 1 means incomplete checks. Exit 15 means the local report could not be opened after an otherwise complete run.

A handle alone cannot establish which APN would be selected, successful activation, IMS registration or voice service. No candidate could also reflect the name, access policy or current connection state. Compare the four rows together.

## Implementation and privacy

[The worker](src/host.c) uses the stock IPC directory lookup with a zero version mask. It submits the two notification requests used by the 1520 server, [cancels](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-cancelioex) only its own pending requests and checks [completion](https://learn.microsoft.com/en-us/windows/win32/api/ioapiset/nf-ioapiset-getoverlappedresult) separately. Each event wait has a 1.5 second limit. An unresolved request retains its event and buffers until process exit. No name registration or packet handling code is included.

The app resolves six functions from the system copy of `CmNet.dll`. Each fixed selector gets a new session with the [925 helper's criteria](../analysis.md#testing-the-windows-prerequisites). The app closes the session without acquiring a connection or reading its configuration. It never loads donor code.

The local log and debugger output contain numeric results, lookup indices, first node and counts. No ports, raw handles, credentials, subscriber identifiers, profile contents or uploads. A new `LumiaQmiProbe-xxxxxxxx.txt` report goes in LocalState with a temporary-folder fallback. Existing reports are left untouched.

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

Only 0.8 is packaged. The standalone utility runs on ARM. Legacy, Status, Controls, Events and Catalog are regression targets for 0.3 through 0.7.

[App tests](tests/test_host.py) cover cleanup, access errors, cancellation races, wildcard lookups and candidate outcomes. The [driver tests](tests/test_directory.py) reproduce the 0.7 screen from synthetic inputs. Separate [server](tests/test_server.py) and [callback](tests/test_callbacks.py) tests use isolated VMs. The app and source distribution exclude OEM binaries and phone logs.
