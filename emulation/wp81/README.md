# Windows Phone 8.1 on Linux

Start with the **Lumia 820** for an offline comparison of the stock and modified system. This lab runs retail ARM32 Windows Phone 8.1 Cyan in a patched QEMU under software emulation. It needs no phone, KVM or guest network. A host-side rebuild and its tests require no Windows image.

[Rebuild script](rebuild.sh) · [Linux source](linux/) · [Offline results](WP81-Lab-Results.html) · [Input models and hashes](linux/models.json)

Download the HTML file and open it locally to inspect the screenshots and search 1,667 System32 DLL names. It includes all its data and makes no network requests.

| Retail disk | Virtual display | What worked on 2 January 2027 |
| --- | --- | --- |
| 820 RM-825 | 820, 480 × 800 | The stock and timer trial guests each returned 820 for 41 × 20. A separate child disk booted back to Start. |
| 925 RM-892 | 1020, 768 × 1280 | With the 1020 ACPI table from the first boot, the 925 reached Start. After the touch correction a child guest returned 925 for 37 × 25. The 925's original profile restarted. |
| 1020 RM-875 | 1020, 768 × 1280 | Start appeared. Navigation stalled and Calculator remains unverified. |

All three showed only a Data Sense tile on Start. Setup completion remains unconfirmed. The 820 trial retained both modified DLLs on disk. Proving the service loaded them and measuring activation intervals require separate observations. See the [timer findings](../../timer/analysis/FINDINGS.md) and [measurement guide](../../timer/trace/README.md). This run did not cover Windows 10 Mobile.

## Rebuild on a clean host

Use x86-64 Linux with Python 3.11 or newer. The tested host ran Debian 13. Choose a **new directory outside the repository** on a local filesystem with sparse files, locks and FIFOs. Avoid spaces, commas and colons in the source build path. Each guest uses 1 GiB of RAM plus emulator overhead. Allow about 8 GiB free for the first guest and its inputs, plus space for the build. More models need additional space.

On Debian 13, install the dependencies once. The compiler and development packages are only needed for a source build. Tk is optional for headless use.

```sh
sudo apt-get update
sudo apt-get install git ca-certificates curl python3-venv python3-tk acpica-tools 7zip \
  libatomic1 libglib2.0-0t64 libpixman-1-0 libpng16-16t64 \
  build-essential pkg-config ninja-build libglib2.0-dev libpixman-1-dev libpng-dev zlib1g-dev
```

Clone the repository or extract the complete GitHub ZIP. Run the following as a regular user. If you already have the checkout, start at its root with the verification command.

```sh
git clone --depth 1 --branch main https://github.com/marsCatXdu/lumia_stuff.git
cd lumia_stuff
python3 verify_kit.py
JOBS=6 bash emulation/wp81/rebuild.sh "$HOME/wp81-lab"
```

The script checks the report, source copies, archive parts, joined SHA-256 and extracted manifest. It creates a Python virtual environment, installs pinned packages, moves the shipped executables aside and builds the ARM emulator, qemu-img and qemu-io. QEMU sources and four dependency archives are included. Pip needs network access or a populated local wheel cache. Reduce `JOBS` on memory-constrained hosts. A failed installation leaves its directory available for inspection. Use a fresh destination for a retry.

The final checks exercise the virtual hardware, both touch resolutions, disk isolation and recorded results. Expect six Linux tests, 37 upstream Python tests and a final “Lab ready” line. The tests do not boot a retail guest. A source build can produce different executable hashes with different compilers or paths. The lab retains the release manifest as `SHA256SUMS.original` and writes `SHA256SUMS` for the installed files.

To use the supplied Linux binaries with the same tests, substitute this command for the source build.

```sh
bash emulation/wp81/rebuild.sh --prebuilt "$HOME/wp81-lab"
```

## Prepare and boot an 820

Use only guest media you are authorized to run. No Lumia FFU, QCDX firmware, Windows DLL, populated guest disk or account is included. From the new lab directory, choose **one** preparation method.

```sh
cd "$HOME/wp81-lab"
. .venv/bin/activate
python3 wp.py prepare 820 /path/to/retail.ffu /path/to/firmware
```

The firmware directory must contain `QEMU_EFI-qcdx.fd` and `nvram.fd`. The extracted README lists the required hashes. Alternatively, from the activated lab run `python3 fetch.py 820` to download the pinned archives from LumiaDB and Internet Archive and prepare the base. Availability of those external archives can change.

For headless use, run these commands in the first terminal. The second command stays in the foreground.

```sh
python3 wp.py new 820 setup
python3 wp.py boot 820 setup
```

In a second terminal, inspect the screen and send input. The first Start screen took about 21 minutes on the test host, including black screens and a lock screen. If asleep, wake with a tap before swiping. Wait for each transition.

```sh
cd "$HOME/wp81-lab"
. .venv/bin/activate
python3 panel.py 820 setup shot current.png
python3 panel.py 820 setup tap 240 410
python3 panel.py 820 setup swipe 240 740 240 40 --ms 650
python3 panel.py 820 setup shot unlocked.png
```

Use `python3 panel.py 820 setup quit` to stop the emulator once disk activity has settled. The optional Tk viewer starts with `bash start.sh 820 setup` in place of the headless launch. The recorded guest tests used headless control. The desktop viewer and WSL remain untested.

For the 925, prepare **both** the 1020 and 925 bases. On a fresh 925 disk, use `python3 wp.py new 925 clean1020` followed by `python3 wp.py boot 925 clean1020 --panel 1020`. Reusing an already failed 925 disk did not work. This configuration retains the 925 system files and substitutes virtual hardware.

The installed `README.md` covers branching, paired control and trial disks, on-screen tests and all model profiles. The first branch seals its stopped parent. Keep the base, ancestor disks and matching NVRAM together. Keep the entire `state/` directory private. `RESULTS.md` links to the captures and raw comparison in `proof/`. `SOURCES.md` lists upstream revisions and licenses.

## Recover the original delivery

The eight pieces under [archive](archive/) reassemble into the original **52,567,776-byte** gzip archive. Run these commands from the repository root to verify the delivery and optionally restore one transferable file. Neither command installs packages or runs the emulator.

```sh
bash emulation/wp81/rebuild.sh --check
bash emulation/wp81/rebuild.sh --archive "$HOME/WP81-Linux-Lab.tar.gz"
```

| Original file | SHA-256 |
| --- | --- |
| WP81-Linux-Lab.tar.gz | `3fcb31f769f9fde6ade9cc8f9fd59da0a49d852be57575a718576a750e2b97dd` |
| WP81-Lab-Results.html | `b3479afa90458a2bec4f352abc0da407d60d0099b58cd1a92fe029ff37564c0d` |

The [Linux files](linux/) are exact review copies of the release scripts, configuration, tests and [touch patch](linux/panel-hid.patch). The installer uses the complete tree inside the archive. For development edit the installed lab and run its [builder](linux/build.py) with a new work path, for example `python3 build.py --work "$HOME/wp81-next" -j 6` in the activated environment.

The project builds on [YZune/windows-phone-qemu](https://github.com/YZune/windows-phone-qemu/tree/554eedd4954a9e0439db5b95f657590c1b460dd7) and [BlueRain-debug/qemu-alpha](https://github.com/BlueRain-debug/qemu-alpha/tree/821040b644bf0c78be398bff10cea0d8d243732a). The Linux additions use [GPL-2.0-or-later](linux/LICENSE). The bundled source trees and upstream notices retain their own license terms.
