# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.13 on the Lumia 925](volte/analysis.md#probe-013-on-the-rm-892) confirmed that Windows rejected the IMS voice setting as unsupported. A separate IMS status error can be reproduced in the [factory driver](volte/analysis.md#why-did-windows-return-0x80004005-for-ims-status) when its card list lacks an ISIM application. [Probe 0.14](volte/probe/) checks the Windows and modem views separately. Actual IMS registration remains unknown.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
