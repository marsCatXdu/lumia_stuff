# One-minute background sync on Windows Phone 8.1

The goal is one successful inbox poll per minute with the screen off and the charger disconnected. This directory contains two diagnostic tools. Neither tool changes how the OS schedules tasks.

## Measure background activity

Use a separate test app that records task starts as one line per event. A sample line is `entry 2026-01-01T10:01:00.0000000Z`. The checker accepts ISO timestamps with UTC offsets and ignores other log lines. Use UTF-8 or BOM-prefixed UTF-16.

Keep the task registration, battery saver setting and network fixed. Record the lock and unlock times on the phone clock. Leave the phone alone for at least an hour, then repeat with the screen on and the app in the background. Use a longer trial to check sustained performance.

Run the following from `timer/` with Python 3.9 or later, replacing the example times. No additional Python packages are required for this step.

```powershell
py -3 measure.py --log inputs/background.log --start 2026-01-01T10:00:00Z --end 2026-01-01T11:00:00Z
```

The default target is 60 seconds. For a two-minute control run, append `--target-seconds 120`. This changes the reporting thresholds only. The checker counts gaps below 75%, above 125% and above 150% of the target. The last count is a subset of the preceding one. These thresholds help flag unusual intervals and do not define a pass criterion.

Check the longest silence including both boundaries. A high average rate can hide long gaps or duplicate starts. The log cannot establish phone power state or distinguish a missing task from a failed log write. For network tests, separately record unique request IDs and successful server receipts.

## Build the foreground reader

**Lumia Policy Reader** reads one REG_DWORD setting chosen at build time. The app requests only `KEY_QUERY_VALUE`, displays a value in decimal and hexadecimal or a read error, then exits when the dialog is dismissed. It requests no extra capabilities, stores no logs and registers no background task.

The default [example](probe/setting.example.json) uses a fictitious key for emulation. For a device test, copy that file to `probe/setting.local.json`, set `key` to the intended subkey below HKLM beginning with `SOFTWARE\\`, and supply the value name in `value`. Use doubled backslashes in JSON. The build embeds the selected location in the executable. Keep local configuration, built packages and phone files out of Git.

Run these commands from `timer/`. Use `python3` on Linux. Zig supplies Clang, the import library generator and the linker. The build and WinRT host are adapted from [the VoLTE probe](../volte/probe/).

```powershell
py -3 -m pip install -r requirements.txt
py -3 probe/build.py
py -3 -m unittest discover -s tests -v
```

Use Windows Phone 8.1 Application Deployment with target **Device** to deploy `probe/build/LumiaPolicyReader.appx` to a compatible development handset. Open **Lumia Policy Reader** and record the dialog before closing it. An unlocked phone can still deny an app access to HKLM. A missing value in the app's registry view requires independent confirmation.

The tests execute the packaged ARM code in Unicorn with simulated registry and WinRT calls, check imports and APPX block hashes, and measure synthetic timestamp logs. They cannot establish whether the phone will load the app, permit the read or wake a background task.
