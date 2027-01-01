# Lumia Timer Trace 0.2 · Windows Phone 8.1 ARM

This diagnostic records silent timer entries on the Lumia 925 and checks for failures while writing the log. It uses the same package identity as Timer Trace 0.1, separate from App1. It has no network code, sends no notifications and makes no changes to the registry, system files, Battery Saver or App1.

## First control

If 0.1 is installed, **repeat the test with that version first**. The previous screenshots showed the [Battery Saver shield](https://images-na.ssl-images-amazon.com/images/I/B17greiznCS.pdf#page=26) at registration and on return. Start with a sufficiently charged phone and leave PolicyPeriod at **120000 ms**.

1. In **Settings → system → battery saver → usage**, disable background activity for **App1 only** to avoid notification wakes. Allow **Lumia Timer Trace**. See [Microsoft's WP8.1 instructions](https://cdn-dynmedia-1.microsoft.com/is/content/microsoftcorp/microsoft/privy/documents/pmc-docs/Windows-Phone-8.1-English-US-EN-US.pdf#page=13). If an app setting is unavailable, record that fact.
2. In Battery Saver's **settings**, turn global Battery Saver **off**. Check that the shield has disappeared. Avoid changing any other settings during the run.
3. Open Timer Trace, tap **Start** from Idle and save the registration screen. Dismiss it, disconnect power and USB, and lock the phone for **6–8 minutes**. Record the lock and unlock times on a separate clock. Leave the screen alone and note any unexpected wakeups.
4. Reopen Timer Trace. Capture **Active** before tapping **Stop**. Look for rows strictly inside the locked window. An entry near unlock can reflect a resume. A short run establishes whether entries appear. Use longer windows to measure cadence.

## If 0.1 still shows zero

Stop the old test first. Preserve any needed logs before deployment. Update using the unsigned ARM `LumiaTimerTrace.appx` and the same WP8.1 Application Deployment setup as 0.1. Verify the per-app setting again. Repeat the control with the same 120000 ms value.

Start checks foreground activation of Recorder.dll without calling its Run method, requests background access, tests a local marker, appends a session header and registers `TimeTrigger(1, false)`, the same request as App1 version 1.0.0.12. Save the exact error stage and code if any step fails. Stop unregisters only Timer Trace's own timer. It leaves the history in app storage.

## Read the report

- **Saver** and **Access** are snapshots of the current phone power mode and the app's reported background status. They cannot establish the state throughout the locked window. An allowed status does not guarantee dispatch.
- **Marker test OK** means the foreground app wrote and read its private LocalSettings value when starting the test. Only interpret the marker for a session that passed this check. If unavailable, use the file rows alone.
- **Rows** counts saved background records. The screen shows the last six and calculates the maximum gap across up to 512 records in this session. A plus sign indicates truncated history.

| Run marker | What the latest available evidence means |
| --- | --- |
| waiting | No later marker was observed since Start. With zero rows, possible causes include a blocked launch, activation failure or inaccessible storage. |
| entered | Run reached the marker. Completion is unknown. The task might still be writing or the final marker update might have failed. |
| saved | The recording code reported a successful file append. Check that the file rows agree. |
| error + hex code | Run reached the recording step and the append failed. For example, 00000005 means access denied. |
| ? | Marker missing, unavailable or unverified. |

The marker is a single value overwritten on each callback. It uses LocalSettings while the log uses LocalFolder and file I/O. Both depend on package storage. A failure affecting both can leave no evidence. If both stay silent, repeat the same test with the app closed and the screen kept on. Keep the phone unplugged and mark any manual screen interactions. This is a diagnostic comparison, not proof about the cause.

- **Trigger / Broker** shows whole-file size and CRC32 matches for the two TimeBroker images. `30s` matches the archived phone version, `wake` matches the subsequent server experiment, `v1` matches an earlier edit, and `backup` matches the saved backup. **PSM match** means the policy DLL matches the archived PSMSRV. A hex code means different file content of the same size. A question mark can mean blocked access, a missing file or an unexpected file size. CRC32 is only a quick diagnostic. These labels cannot establish which copy a running service loaded. The 30s label describes a recurrence unit in the modified files. It does not predict dispatch every 30 seconds. For full byte comparison, see [the audit](../analysis/FINDINGS.md).
- **Stamp** is a best-effort read of the change stamp for the policy notification identified in the recovered system images. The first line is sampled when opening the app. Each row samples the stamp shortly after taking the entry timestamp. A stamp difference does not count launches or missed tasks. Compare rows with each other. When stamps advance regularly, two starts with the same stamp support the possibility of another dispatch between policy notifications. This cannot prove which event launched either task. A constant value, zeros throughout, or a question mark makes the stamp inconclusive. The timestamp log still works. The app never subscribes to this signal or publishes anything.
- **Gap** is the rounded difference between consecutive uptime readings. The largest gap on the phone excludes the time before the first entry and after the last one. For long runs, check the UTC timestamps and both window boundaries in the full log. Never calculate a gap across a reboot. Stop and start a new measurement after reboot or when switching the tested interval.
- An unchanged registration and multiple 120-second intervals amid shorter gaps are compatible with a periodic callback plus other opportunities to dispatch. A lack of entries can also arise from registration, activation, logging or access failures. Verify a screen-on background control before diagnosing standby.
- Only after a longer successful locked control, a subsequent experiment can test **60000 ms**. Keep App1 paused if practical, use Timer Trial to change the value, restart and verify with Policy Reader, then start a new trace. Try one hour first. The setting is global and may increase power use. Use Timer Trial to restore the original **1800000 ms** after testing. Do not change any DLL during these comparisons.

## Full log and source

The private file is `LocalState\\timing.log`. A line begins with `start` (session header), `sNoMk` (session header with unavailable marker) or `entry` (task), followed by UTC time, local clock time, 32-bit uptime in milliseconds, unsigned stamp, stamp-query status in hex and PolicyPeriod in milliseconds. Zero in the policy column can also indicate an unavailable read. The file contains no notification content. The app writes one 83-byte row per successful capture. A logger write failure can hide an invocation.

For an exact window, copy the log locally and use the [included timer log checker](analysis/measure.py) with the actual start and end times.

```powershell
py -3 analysis/measure.py --log timing.log --start 2026-01-01T10:00:00+08:00 --end 2026-01-01T10:20:00+08:00 --target-seconds 120
```

The included build uses Zig 0.13.0, Clang and LLD. From the extracted directory, run the following with Python 3.9 or later. Use `python3` on Linux. The generated package is `probe/build/LumiaTimerTrace.appx`.

```powershell
py -3 -m pip install -r requirements.txt
py -3 probe/build.py
py -3 -m unittest discover -s tests -v
```

The tests run the packaged ARM foreground program and task module with simulated WinRT, file, clock and registry services. They verify packaging, registration, activation calls, silent logging, error handling and removal. Version 0.1 registered on the phone and read the policy stamp. At release, version 0.2 had only been tested in ARM emulation. See the main handoff guide for follow-up observations. The real phone must still verify the background host, storage permissions and screen-off cadence.

Technical references include the [WP8.1 background task model](https://mtaulty.wordpress.com/2014/04/04/m_15167/), [WinRT background interfaces](https://github.com/microsoft/windows-rs/blob/master/crates/libs/windows/src/Windows/ApplicationModel/Background/mod.rs), and the [native change-stamp query signature](https://ntdoc.m417z.com/ntquerywnfstatedata). The last interface is undocumented on this handset and the probe treats it as optional.
