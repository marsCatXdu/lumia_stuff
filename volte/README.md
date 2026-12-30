# Lumia VoLTE research

[Analysis](analysis.md) · [Firmware inventory](results/images.csv) · [QMI service tables](results/services.csv)

This experiment checks whether the stock Snapdragon S4 client can interpret the IMS message definitions used in the [Lumia 1520 kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e). It runs two Qualcomm functions under ARM emulation. No phone, Windows installation or cellular network is required.

## Replay the ARM experiment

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

The preparation step retrieves about 4.7 MiB over HTTPS. It reads four ranges from two public factory FFUs and one Mi 4 DLL from a pinned GitHub commit. Each of the five input files must match the SHA-256 in [inputs.json](replay/inputs.json). The manifest uses zero-based byte offsets and lengths for those exact releases.

For a completely local run after installing dependencies, put the two factory FFUs and the Mi 4 QMI DLL under `originals/` with the filenames in the manifest. Replace the preparation command with `python replay/prepare.py inputs --source originals`. Use a new input directory when preparing files and a new output directory for each replay. A previously prepared input directory can be reused. Run Python with assertions enabled.

Both comparisons should be silent. The 474 metadata checks compare the returned C structure size against the compiled service descriptor. The six encoding checks use the common SIP flag of request `0x002A` with the 14-byte or 32-byte structure specified by each table. A recorded `match=False` with return code `-48` is the expected rejection of a newer definition by the older library.

The emulator passes arguments in R0–R3 and on the stack. It maps the service definitions read-only and models the C runtime calls for memory operations and setjmp/longjmp. It does not initialize Windows services or issue driver I/O.

## Data

| File | Contents |
|---|---|
| [images.csv](results/images.csv) | Twelve factory image URLs, internal versions, driver fingerprints and block counts |
| [sha256.csv](results/sha256.csv) | Paths, lengths and hashes for 327 selected files |
| [services.csv](results/services.csv) | Compiled message IDs and raw file offsets. A blank minor version indicates the older layout |
| [dependencies.csv](results/dependencies.csv) | The kit’s named Qualcomm and CmOemUtil imports and matching exports |
| [singapore.csv](results/singapore.csv) | Postpaid profiles for Singtel, M1 and StarHub on the three Singapore S4 builds and both 1520 builds |
| [lengths.csv](results/lengths.csv) | Metadata results. A blank output means the function returned no length |
| [encode.csv](results/encode.csv) | Encoding results. The wire column contains the payload only |

The replay uses the Singapore 925, the UK 1520 and a Mi 4 QMI daemon. The twelve-image survey establishes whether the same radio software appears across models and regions.
