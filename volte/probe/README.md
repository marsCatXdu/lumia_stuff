# Lumia QMI Probe 0.1 for Windows Phone 8.1

This ARM app checks whether a Lumia 925 can reach Qualcomm IMS settings and registration services through the phone's own `qccium8960.dll`. The reference image is the Singapore RM-892, OS package `8.10.12393.890`, firmware `3051.50009.1424.0018`. Other builds may differ. No physical handset result has been recorded yet.

The app uses eight fixed read requests. It never dials, initiates IMS registration, edits a profile or writes modem settings. It saves a local report and sends the same lines to the debugger. It has no upload facility. The package contains no OEM binaries.

## First run

1. Use your existing WP8.1 development deployment tool to deploy **LumiaQmiProbe.appx** to the phone. This is an unsigned ARM development package with publisher `CN=LumiaStuff`. Follow your tool's normal signing procedure if required. A deployment error is a packaging or policy result. Record the exact code and stop there.
2. For a cellular baseline, use a SIM that normally gets LTE on this phone. If convenient, turn Wi-Fi off and wait for LTE. Service discovery can run without LTE, but registration and availability then have a different interpretation. Keep the phone awake.
3. Launch **Lumia QMI Probe** once. The screen may be blank while it runs. Each GET has a two-second timeout. Initialization and cleanup can take additional time.
4. **Photograph or capture the result before dismissing it.** The app exits after the dialog. If the app closes without a dialog, record whether the splash screen appeared. If accessible, the report is `LumiaQmiProbe-xxxxxxxx.txt` under the app's LocalState or the indicated temporary folder. A report ending in `[end]` is complete.

Share the result dialog or the probe's text file. The RM variant, OS build, carrier and LTE indicator are useful context. Crop unrelated notifications and omit device and subscriber identifiers. The probe discards revision strings, operator and cell identifiers, raw packets and IMS error text from its reports.

The optional standalone **LumiaQmiProbe.exe** is for an ARM Windows environment already able to run native tools. It takes no arguments and tries the executable's directory first, then the temporary directory. The APPX has its own executable and needs no files from the standalone build.

## Interpret the screen

The first control is **DMS control OK**. This means a Device Management Service request returned a successful QMI result. IMS settings and IMS application status (IMSA) are separate services.

| Observation | What it establishes |
|---|---|
| Loader or missing function error | Windows could not load the client or resolve its API. No service query ran. |
| `Lookup DMS/IMS/IMSA -2/-2/-2` | No matching endpoint was visible. Denied access to the device handles produces this exact result in the reference DLL. |
| DMS OK, IMS or IMSA unseen | At least one service responds. The missing service could depend on protocol version, transport, permissions or firmware. |
| `IMS GET OK/Q94` | Example of an accepted VoIP GET and a QMI error on QIPCALL. The two requests must be evaluated independently. |
| `IMSA GET OK/OK` | Both registration and service-status queries responded successfully. Inspect the fields to learn the reported state. |
| `Voice status 2` | The referenced IMSA schema reports full voice service. Confirm access technology and eventually test two-way LTE calling separately. |

The lookup numbers are client return codes, in DMS, IMS, IMSA order. Each GET pair follows the order in the table below. `-` means skipped, `T` precedes a transport error, `Q` precedes a modem error, and `bad` marks a missing or malformed result. `?` means no usable field was returned. It does not mean disabled. `Registered` is a legacy boolean. `Reg state` is the newer enumeration. Keep the raw values when comparing firmware versions.

The exit code summarizes probe execution. Even exit 0 can occur when IMSA is missing.

| Exit | Meaning |
|---|---|
| 0 | At least one successful GET, no recorded open, query or release failure |
| 1 | Some GETs succeeded, at least one other operation failed |
| 10 / 11 | DLL path or load error / missing export |
| 12 | No visible services |
| 13 | Services visible, no valid QMI result |
| 14 | Valid QMI replies, all returned errors |
| 15 | No usable log at the end of an otherwise successful query run |

## Requests and compatibility

All IDs in this table are hexadecimal. Reports use decimal. The probe looks up at most four endpoints per service and queries the first one it can open. An unsuccessful release stops the run.

| Service | ID / major | Empty GET messages |
|---|---|---|
| DMS | 02 / 1 | 23 revision, used only as a control |
| NAS | 03 / 1 | 4D system information, selected LTE voice flags only |
| VOICE | 09 / 2 | 1E supported messages, checks whether dial is advertised |
| WDS | 01 / 1 | 1E supported messages, checks whether current settings is advertised |
| IMS | 12 / 1 | 29 VoIP configuration, 37 QIPCALL configuration |
| IMSA | 21 / 1 | 20 registration, 21 service status |

The 925's [compiled radio tables](../results/services.csv) include IMS 29 and omit 37. No matching IMSA table was found in that radio DLL. The probe uses short v4 service descriptors and the stock client's raw interface so these requests can be tested independently of the radio DLL's compiled message definitions. The service header is used for lookup and client initialization only. The RM-892 entry point takes six initialization arguments. Its raw send function checks for a non-null request pointer even for length zero.

The [legacy IMSA definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.c#L38-L90), [QIPCALL fields](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.c#L962-L980) and [libqmi IMSA definitions](https://github.com/linux-mobile-broadband/libqmi/blob/main/data/qmi-service-imsa.json) guide decoding. Optional field layouts may vary. A VoLTE flag, IMS registration and a completed voice call are three different measurements.

## Build and test

From the repository root on Linux with Python 3.12, run the following commands with assertions enabled.

```bash
cd volte/probe
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python build.py
python -m unittest discover -s tests -v
```

The build uses Zig's Clang and LLD for Thumb-2 and creates the APPX locally under `build/`. No SDK or radio DLL is needed for this step. The tests check the package structure, block hashes, ARM image and app-container flag. They execute both ARM programs under Unicorn with simulated Windows APIs, WinRT and QMI. They do not validate the package with the Windows Phone SDK, model AppContainer enforcement or run the phone's UI.

For the optional stock-client tests, use the [replay preparation step](../README.md#replay-the-arm-experiment) from `volte/` to populate `inputs/` once, then repeat the tests. They skip if the client is absent and reject a different DLL hash.

| Stock-client experiment | Observed on the reference DLL in Unicorn |
|---|---|
| No initialized transport | All six lookups returned `-2`. |
| Run the original DLL process-attach routine and simulate Windows denying device opens | The six lookups attempted six IPC and 36 QMUX opens in total. All six returned `-2` again. |
| Synthetic transport that times out | The stock DLL emitted eight seven-byte request headers with zero payload. All eight waits used 2,000 ms and returned client code `-3`. |
| Synthetic transport that answers | The same eight requests went through stock lookup, initialization and raw send. The stock receive routine delivered the synthetic replies and the app displayed the expected status. |

The transport tests use the original release function with simulated close completion. Timing, asynchronous delivery, permissions, RF, modem support and carrier behavior still require real hardware.
