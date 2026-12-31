# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.14 on the Lumia 925](volte/analysis.md#probe-014-on-the-rm-892) found a ready USIM and no ISIM. The 925 factory driver reproduces the Windows IMS error and both application counts. In a [synthetic call test](volte/analysis.md#how-do-the-drivers-classify-the-same-ip-call), the 925 preserved the IP call type internally while its Windows record remained ordinary voice. The 1520 reported IMS. [Probe 0.15](volte/probe/) compares the installed files and reads the modem's call list directly. IMS registration and VoLTE remain unverified.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
