# What controls the Lumia 925 timer

Analysis dated 31 December 2026. Target RM-892, Windows Phone 8.1. The three inspected ARM images report file version 6.3.9651.0. The reported OS version was 8.10.12393.890. Exact file hashes in `hashes.json` identify the analyzed snapshot independently of either version label. The supplied archive lacks the registry hive and raw device log.

## Main finding

A WinRT timer has a due time and a separate opportunity to be serviced. In the recovered code, a due event can sit in a queue until the system publishes a policy notification or another qualifying event occurs. The old DLL edits changed eligibility. The most direct control over regular queue visits is the phone's `BackgroundModel\Policy\PolicyPeriod` DWORD, in **milliseconds**.

A November trace recorded 15 task entries after registration. Eleven form a five-hour sequence with ten gaps of 1800.389–1801.019 seconds, averaging 1800.770 seconds. Four other entries interrupt it. A relative 1800-second timer rearmed after each callback, with a one-second batching window, is consistent with this gradual drift. Timing alone cannot establish the value on the handset. The compiled default is 900 seconds. The upper clamp is 1800 seconds.

## Evidence in the DLLs

All addresses below are hexadecimal relative virtual addresses of the archived files. Field offsets such as +0x68 are relative to live objects. Function roles are inferred from data flow and imports.

| Module and location | Observed behavior |
| --- | --- |
| PSMSRV, 0xAAC8–0xAACC and 0xAB22–0xAB52 | Initializes the field at +0x25C to 900000 and opens the machine-wide BackgroundModel policy key. |
| PSMSRV, 0xAD50–0xAD5E, 0xB3C2–0xB3DA, 0x104BC–0x104CC | Queries `PolicyPeriod`. Requires type 4 and four bytes. The read value goes directly to the period logic. |
| PSMSRV, 0xADEE–0xADF6 and 0xFC80–0xFCA2 | Positive inputs clamp to [60000, 1800000]. Zero is special. The default and upper bound are distinct. |
| PSMSRV, 0xAC0E–0xAC48 and 0x3A40–0x3A86 | Creates the thread-pool timer with callback 0x3A40. The callback runs policy work before rearming `TpSetTimer` with a relative due time of −10000 × milliseconds, period 0, window 1000 ms. This permits drift. |
| PSMSRV, 0x3AE8–0x3B12 and 0x3C48–0x3C66 | Updates shared quota counters, then publishes Windows Notification Facility state `0x41C6072FA3BC0875`. This is a global policy cycle. |
| PSMSRV, 0x13D1A–0x13D48 and 0xFEBC–0xFEFC | Watches registry changes, rereads policy and can rearm on a period change. Rebooting gives a reproducible initial state, especially for rollback. |
| TimeBrokerServer, 0x16CFA, 0x1FB44, 0x1F948, 0x18388–0x183A8 | Subscribes to the same 64-bit state, using the callback at 0x101BC. The closure at 0x13B8 leads through 0x24690 and 0x2431C to dispatcher mode 1. |
| TimeBrokerServer, 0x23FCC–0x23FF0 | Mode 1 visits the queue at +0x68, then +0x28 and +0x38. The +0xC8 and +0xD0 timer callbacks use mode 2 and skip +0x68. Changing the wake flag leaves this selection intact. |
| TimeBrokerServer, 0x1461C–0x14658, 0x24480, 0x241E8 | The service's resume event 7 also reaches mode 1. This is a plausible source of off-cycle runs. No power trace links any specific extra entry to a resume. |
| TimeBrokerServer, 0xD640, 0xD816–0xD826, 0xDC94, 0xDF54 and 0xE006 | Selects events whose queue key precedes the current time. An eligible event can call `BiSignalTriggerEvent` through the import thunk at 0x19690. A signal does not prove the phone launched the task. |

## The period requested by App1

In the archived trigger DLL at 0x1DC0 the WinRT constructor emits event type 2. For a request of 1 the changed multiplier and original subtraction yield an anchor 870 seconds before registration. Server addresses 0xD09E, 0xD278 and 0x13C6C–0x13CB0 build the event. The requested count feeds the recurrence at +0x88. The separate field at +0x78 is used in a late-event check. The server's comparison with 1800 at 0x19F54 belongs to a different event type.

The recurrence routine at 0xE658 projects the anchor onto a recurring schedule. Under a 10 ms simulated registration delay the first queue key was registration +29.5 s for count 1 and +59.5 s for count 2. The unchanged 900-second subtraction is an integer number of both periods. The replay found no half-hour delay caused by that subtraction. The type-2 enqueue path at 0xE0C2, 0xE1B4 and 0xE2FC places the lower edge of the event window into +0x68.

The first policy experiment kept App1 1.0.0.12 and its request of 1. With these modified DLLs that means 30-second eligibility, letting each minute-scale visit find an eligible task. Count 2 would mean nominal 60-second eligibility on this specific pair. It would also change a second variable. Neither count promises one execution per minute.

## Offline tests and limitations

The replay uses hash-checked ARM Thumb-2 instructions, synthetic machine state and mocked system calls. It verifies the registry conversion and callback routing separately, then drives a one-event queue with supplied visit times. File-time conversions use an identity round trip. It mocks allocation, locks, selected accounting helpers, an eligible package and the final service call. It cannot measure actual wakeups, quota exhaustion, scheduled app execution, logging failures or network activity.

| Test with the recovered count of 1 | Calls reaching the mocked BI boundary |
| --- | --- |
| 2 supplied visits at 1800-second spacing | 2 |
| 30 supplied visits at 120-second spacing | 30 |
| 60 supplied visits at 60-second spacing | 60 |
| Mode 2 at 60.2 seconds, then mode 1 at 60.3 seconds | 0, then 1 |
| 60 visits beginning at 59.3 seconds and spaced 60.8 seconds apart | 61, including one duplicate at 2369.7 seconds |

The drift test uses a fixed clock within each dispatch. The half-second lower edge of the window can let the same drain loop see a newly queued event immediately. Real elapsed time and host behavior may change this result. The original time-stamped phone trace is omitted from the reusable version.

### Reproduce with private inputs

Use the verified three-file Replay directory made by [make_pair.py](make_pair.py). The replay checks hashes, emulates selected code and never writes to a phone. The separate [checker](check_phone.py) accepts local DLLs and an optional offline SOFTWARE hive or App1 log. Keep all inputs and reports private.

```sh
python -m pip install unicorn==2.1.4
python replay.py /path/to/private/Replay
```

See [the project guide](../../Lumia-Reuse-Guide.md) for later phone observations and the limits of this experiment.
