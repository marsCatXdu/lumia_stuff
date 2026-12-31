# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.5 on a Lumia 925](volte/analysis.md#probe-05-on-the-rm-892) showed 3GPP SMS readiness alongside two messaging errors. IMS voice availability remains unknown. In [ARM emulation](volte/analysis.md#what-windows-receives), both tested 925 reporting paths exposed only SMS on successful IMS messaging registration. The 1520 could report voice separately. Probe 0.6 tests whether the 925 can deliver IMS events directly to a temporary app listener.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
