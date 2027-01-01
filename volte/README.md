# Lumia VoLTE research

**Research stopped on 1 January 2027 at probe 0.41.** We did not establish a working VoLTE call. The last reported handset test was [0.40](analysis.md#probe-040-on-the-rm-892) on a Lumia 925 RM-892 running Windows Phone 8.1 (8.10.12393.890). The Lumia 920 and 1020 were part of the firmware comparison only.

[Lumia 925 project history](history.md) · [Analysis](analysis.md) · [Firmware inventory](results/images.csv) · [QMI service tables](results/services.csv)

## What we achieved

| Experiment | Result |
|---|---|
| [Firmware comparison](analysis.md#the-experiment) | We examined 12 factory images. In ARM emulation, the Snapdragon S4 client read all 37 entries in the 925’s IMS settings table. It rejected the newer 1520 and Mi 4 tables, ruling out a direct transplant with that client. |
| [LTE data](analysis.md#probe-022-on-the-rm-892) | The phone could browse with Wi-Fi off. We found the active IPv4 session on channel 4.19, which explained why the first channel we queried appeared disconnected. |
| [Separate data session](analysis.md#probe-027-on-the-rm-892) | The modem assigned a distinct IPv4 address to a temporary `ims` profile. We closed the session, removed the profile and verified the primary connection and default route. |
| [IP voice call](analysis.md#probe-039-on-the-rm-892) | The modem acknowledged the dial request in 31 ms. The second phone never rang. The probe ended the attempt at its 15-second limit, before any conversation was observed. |

## What was still missing for VoLTE

1. **A usable IMS signaling path.** For a Windows IMS client, we needed a reachable carrier proxy (P-CSCF). [Repeated checks](analysis.md#probe-028-on-the-rm-892) found no matching Windows interface for the second address and no usable proxy in the modem replies. [Windows denied the profile write](analysis.md#probe-034-on-the-rm-892) before Connection Manager could try to connect. Whether the modem could handle signaling internally remained open.
2. **IMS registration and cellular voice service.** The network advertised support for IMS voice. The modem’s registration and service queries both returned `Q3` (internal error), leaving both states unknown. We captured no carrier rejection.
3. **A connected call with two-way audio.** Neither the [stock dialer](analysis.md#probe-035-on-the-rm-892) nor the direct modem test demonstrated ringing, an answered call on LTE or audio in both directions. We never isolated a single cause for the stalled setup.

## Where testing stopped

Probe 0.40 could not read the original IMS test-mode setting through either QMI or Windows. It sent no change. The [final 0.41 build](probe/) added a separately confirmed request to turn test mode off. **No handset result was reported for 0.41.** Its 488 offline tests covered the app and simulated modem responses. They could not establish whether the 925 would accept the change or register.

The [experimental setting](analysis.md#probe-041-design) may persist after reboot and affect calls or SMS. With the original value unknown, there is no verified way to restore it.

## Replay the ARM experiment

The offline experiment checks whether the stock Snapdragon S4 client can interpret the IMS message definitions used in the [Lumia 1520 kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e). It runs two Qualcomm functions under ARM emulation. No phone, Windows installation or cellular network is required.

From the repository root, on Linux with Python 3.12 and curl, run the following commands.

```bash
cd volte
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r replay/requirements.txt
python replay/prepare.py inputs --fetch
python replay/replay.py inputs reproduced
diff -u results/lengths.csv reproduced/lengths.csv
diff -u results/encode.csv reproduced/encode.csv
```

The preparation step retrieves about 14.3 MiB over HTTPS. It reads twenty-seven ranges from four public factory FFUs and three Mi 4 DLLs from a pinned GitHub commit. Each of the thirty input files must match the SHA-256 in [inputs.json](replay/inputs.json). The manifest uses zero-based byte offsets and lengths for those exact releases.

For a completely local run after installing dependencies, put the four factory FFUs and the three Mi 4 DLLs under `originals/` with the filenames in the manifest. Replace the preparation command with `python replay/prepare.py inputs --source originals`. Use a new input directory when preparing files and a new output directory for each replay. The original five files still suffice for the replay. For complete [probe tests](probe/#build-and-test), prepare a fresh directory with the additional Windows drivers and libraries, RM-892 ACPI table and MBB registry package, Singapore carrier cabinet, T-Mobile 925 radio and Wi-Fi Calling components and Mi 4 data and RTP components. Entries flagged `probe_only` are optional for the replay. Run Python with assertions enabled.

Both comparisons should be silent. The 474 metadata checks compare the returned C structure size against the compiled service descriptor. The six encoding checks use the common SIP flag of request `0x002A` with the 14-byte or 32-byte structure specified by each table. A recorded `match=False` with return code `-48` is the expected rejection of a newer definition by the older library.

The emulator passes arguments in R0–R3 and on the stack. It maps the service definitions read-only and models the C runtime calls for memory operations and setjmp/longjmp. It does not initialize Windows services or issue driver I/O.

## Reproduce the firmware survey

The survey is independent of the ARM replay. It reads the MainOS partition of the twelve recorded Windows Phone 8.1 images and compares them with three DLLs from the Mi 4 kit. From `volte/`, use the same virtual environment with the native libarchive runtime installed. On Debian or Ubuntu that library is usually provided by `libarchive13` or `libarchive13t64`.

```bash
python -m pip install -r requirements-survey.txt
python survey.py work/survey --fetch
```

The first run downloads about **1.3 GB** of selected FFU ranges and donor files. It stores them in the ignored `work/` directory. Rerun with `python survey.py work/recheck --cached` for an offline comparison. Use a new output directory for each run.

With complete local images, use `python survey.py work/local --source originals` instead. Store the twelve FFUs directly under `originals/` using the filenames from [images.csv](results/images.csv), alongside the three [Mi 4 DLLs](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e/System32).

The catalog columns in `images.csv` identify the input releases. The paths in `sha256.csv` select files and the recorded lengths and hashes verify them. The [FFU reader](ffu.py) follows the disk block map, GPT and NTFS file table, checking accessed blocks against the embedded hash table. It supports the single-store layout and contiguous NTFS file table found in these releases. It does not validate vendor signatures.

The [survey](survey.py) reads the selected radio library from the SYSTEM hive, scans compiled QMI service tables, compares named imports and exports, and resolves the Singapore operator profiles. It checks all five regenerated CSV files byte for byte against the reference results. The downloaded files stay local.

### Compare factory provisioning

With the same survey dependencies and range cache, run the following from `volte/`. Add `--fetch` for missing ranges or `--source originals` for local FFUs. The script verifies and summarizes the named NVI files without executing the instructions.

```bash
python provisioning.py
diff -u results/provisioning.csv reproduced/provisioning.csv
```

## Data

| File | Contents |
|---|---|
| [images.csv](results/images.csv) | Twelve factory image URLs, internal versions, driver fingerprints and block counts |
| [sha256.csv](results/sha256.csv) | Paths, lengths and hashes for 327 selected files |
| [provisioning.csv](results/provisioning.csv) | Voice preference instructions and write counts in 28 full and update templates |
| [services.csv](results/services.csv) | Compiled message IDs and raw file offsets. A blank minor version indicates the older layout |
| [dependencies.csv](results/dependencies.csv) | The kit’s named Qualcomm and CmOemUtil imports and matching exports |
| [singapore.csv](results/singapore.csv) | Postpaid profiles for Singtel, M1 and StarHub on the three Singapore S4 builds and both 1520 builds |
| [lengths.csv](results/lengths.csv) | Metadata results. A blank output means the function returned no length |
| [encode.csv](results/encode.csv) | Encoding results. The wire column contains the payload only |

The replay uses the Singapore 925, the UK 1520 and a Mi 4 QMI daemon. The twelve-image survey establishes whether the same radio software appears across models and regions.
