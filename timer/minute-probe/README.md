# Minute Probe for the Lumia 925

The first question is whether the installed Windows Phone 8.1 scheduler starts a Silverlight agent roughly every 60 seconds with the screen locked. The second is whether those starts lead to completed network requests. This kit separates those measurements. It leaves the phone's system files alone.

## First run on the phone

1. Keep the current firmware and scheduler in place. Record the OS version from **Settings → about → more info**, the battery percentage and the test start time. If you have a copy of the installed DLL, keep it with these notes.
2. Use the Windows Phone **Application Deployment** tool on a Windows PC with a USB connection. Choose **Device** and deploy `out/MinuteProbe.xap` to a phone that already accepts developer apps. This is an unsigned development XAP. Bootloader access alone does not establish developer deployment support. If you need the original installation media, see the [Microsoft SDK download page](https://www.microsoft.com/en-us/download/details.aspx?id=35471) and its [English ISO](https://download.microsoft.com/download/9/3/8/938A5074-461F-4E3D-89F4-5CE2F42C1E36/wpsdkv80_enu1.iso). The original SDK targeted Windows 8 x64. Its deployer and USB drivers are untested here on recent Windows versions.
3. Disconnect the debugger and USB. Turn Battery Saver off and allow the app to run in the background. Open **Minute Probe**. Leave the PC address blank and tap **Start OS** once. Exit to the Start screen and immediately lock the phone. Leave it untouched on battery.
4. Use 20 minutes for a quick check. If the app shows few or no starts, do a 90-minute observation to distinguish a slow schedule from no execution. A 20-minute window alone cannot rule out the standard roughly 30-minute interval. If you can wait, begin with 90 minutes.
5. Reopen the app and tap **Refresh**. Record the scheduled status, last exit reason, number of starts, time to first start, longest gap and final silent interval. A screenshot is enough for a first look. Tap **Stop**. Send the timing log before starting a new run. The UI shows the most recent run.

No server, inbox, SIM or Android device is needed for this first pass. Do not press **Start dev** during an OS run. The app registers a two-day expiration as a precaution for an unattended test. Stop it when finished.

## Export and test Wi-Fi

Use a trusted private LAN during the test. The server uses plaintext HTTP and has no authentication. It receives random run IDs, request IDs and optional timing logs. Keep it off the public Internet and close it after the test. There is no notification content. The Python scripts use only the standard library. Use Python 3.8 or later.

Run the following on the PC, replacing the example IP with its own LAN IPv4 address. Keep the PC awake and allow TCP port 8765 on the private LAN for the phone. Substitute `py -3` for `python3` on Windows if needed.

```sh
python3 probe_server.py 192.168.1.20
```

Open `http://192.168.1.20:8765/` on the phone to check reachability. In the app, type the PC address and tap **Send timing log**. This also works after a local-only test. The server prints the filename. Export after stopping so that the final silent interval is included. For a local-only result, omit the CSV argument below.

```sh
python3 analyze.py run-REPLACE-WITH-YOUR-FILENAME.tsv --arrivals arrivals.csv
```

For the network run, keep the address entered and tap **Start OS**. Each activation attempts one GET with an 8-second timeout and validates an echo containing that request's ID. No automatic retry or toast changes the measurement. The server logs request arrivals. The handset records a successful round trip only after the expected body arrives.

| Run | Configuration | What to look for |
| --- | --- | --- |
| A | Start OS, address blank, on battery | Natural scheduling with minimal work |
| B | Start OS, PC address, same conditions | Extra delays, timeouts and unanswered requests |
| C | Start dev, address blank | Whether the OS honors a separate 60-second test request |
| D | Repeat the useful mode overnight, on battery | Long silent gaps and battery cost, including a comparable idle night |

Keep the Wi-Fi setting and other background apps unchanged between A and B. If run A is unstable, prioritize C before B. A charger-only repeat can isolate sensitivity to power state. Compare the same screen-off period and use a separate run for each condition.

**Developer mode is a diagnostic control.** The foreground app requests the first 60-second launch. Each invocation requests another before any HTTP work. The underlying periodic registration still exists. A successful request records REQUEST, but only START proves execution. A dev run can include both kinds of wake-up. A dev result cannot validate the installed scheduler modification. If the OS rejects the request, the log shows ARM_ERROR.

## Read the evidence

| Observation | Interpretation |
| --- | --- |
| Long gaps between START records with the address blank | Inspect scheduling, background permission, power state and any failed agent launches. Network latency cannot explain these gaps. |
| Starts are regular, but validated OK records are sparse | Compare the matching request IDs in the phone log and server CSV. |
| START with no arrival at the PC | Investigate connection setup, Wi-Fi sleep or an interrupted agent. Check PC uptime and the correct CSV first. |
| Arrival with no OK | The request reached the server. Look for a timeout, bad reply, process termination or failure to write the log. |
| START with no terminal event | Check LastExitReason, power state and storage. If Stop happened at the same time, the invocation may have been cut off. |
| Starts appear in bursts after unlocking | Repeat without touching the phone and record when the screen came back on. The mean interval alone can hide long gaps. |

The report uses nearest-rank gap percentiles. I chose 90 seconds as a diagnostic threshold. The first and last intervals bound periods with no recorded service. The longest gap between successful polls matters for a notification arriving just after a successful poll. Measure that gap alongside the median.

Each TSV row contains UTC .NET ticks, event, detail and an unsigned system tick count in milliseconds. SCHEDULED is the OS-reported last scheduled time converted to UTC ticks. Treat it as supplementary metadata. The second clock helps flag jumps, sleep accounting or a reboot. The PC measures its own gaps with a monotonic clock. Match IDs across devices without subtracting unsynchronized timestamps.

## Preserve the currently installed DLL

If the system partition is already readable, copy the installed `Windows\System32\BNService.dll` to your PC. A direct copy of the file is sufficient. Keep the stock version from the exact same build separately if available. The optional helper accepts a copy of a DLL or a mounted MainOS root. Run the kit on the PC away from the phone's storage.

```powershell
py -3 snapshot.py "D:\LumiaCopies\BNService.dll" --os "8.10.xxxxx.xxx" --tag installed
```

Replace the OS placeholder with the displayed version. The helper reads the input, writes a new timestamped directory under `snapshots`, verifies the copy and records its SHA-256 and PE header metadata. It never loads the DLL as code. A copy labeled installed may already be modified. Keep a second independent copy of the kit and the snapshots. The Lumia 800 offsets are specific to a different OS image.

For an optional local comparison, install the packages listed in `tools/analysis-requirements.txt` in a Python virtual environment. Run `python3 tools/compare_scheduler.py installed/BNService.dll --stock stock/BNService.dll` on copies. Omit the stock argument to identify a single file. The utility checks the file version, architecture, timestamp field and section layout before counting changed bytes. It does not modify or execute either DLL. Matching fields alone cannot establish that both copies came from the same OS build.

## Rebuild on Linux

The included XAP is already compiled. The following reproduces the tested environment on Debian 13 x86-64 with Python 3, dpkg-deb, a working CA store and Internet access. Run from this directory.

```sh
python3 tools/linux_build.py
```

This checks SHA-256 hashes for the pinned Debian packages, extracts Mono and cabextract under `.work`, downloads the SDK core CAB from the official English ISO, builds the two assemblies, validates the manifest and runs the host tests. It requires no system installation or administrator access. The source kit contains no third-party SDK or compiler binaries.

If pinned Debian packages move, use system Mono with `mcs`, `mono` and `cabextract` available. The following also works with those tools already installed.

```sh
python3 build.py
python3 tests/test_host.py
python3 tests/test_tools.py
```

The first build requests only 40,163,652 bytes from the Microsoft ISO and checks the CAB hash. If range downloads fail, use `python3 build.py --cab /path/to/packages/MobileTools/wpsdkcore/WPSDK_en.cab` from the same English ISO. The **wpsdkcore** and **wpsdk** CABs have the same name and different contents. The pinned CAB can trigger a trailing-bytes warning from cabextract. Save `.work/WPSDK_en.cab` and `.work/debian/debs` privately if offline rebuilding matters. These two caches plus the source tree support a later build on the same platform. The optional Windows build branch uses the .NET Framework C# 5 compiler and expand.exe. Only Linux was tested.

## Verification scope

The app targets the Windows Phone 8.0 Silverlight API on WP8.1. It uses a separate ScheduledTaskAgent assembly. Its sole declared phone capability is networking. No WinRT TimeTrigger is used. The build checks the WP8 schema, embedded XAML streams and XAP entries. Desktop tests substitute the scheduler callbacks and an assembly-scoped isolated store. They exercise the real agent C# source against a local HTTP endpoint. They cannot establish phone installation, real scheduling, lock-screen operation, power consumption or Wi-Fi availability on the Lumia.

Microsoft references cover [periodic task API and supported versions](https://learn.microsoft.com/en-us/previous-versions/windows/apps/hh203164(v=vs.105)), [stock agent constraints](https://learn.microsoft.com/en-us/previous-versions/windows/apps/hh202942(v=vs.105)), [agent registration and developer test launches](https://learn.microsoft.com/en-us/previous-versions/windows/apps/hh202941(v=vs.105)) and [debugger and storage behavior](https://learn.microsoft.com/en-us/previous-versions/windows/apps/hh202944(v=vs.105)).
