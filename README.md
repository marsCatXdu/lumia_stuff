# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.17](volte/analysis.md#probe-017-on-the-rm-892) temporarily advertised an IMS data service on the Lumia 925. Windows added and removed it cleanly. No request arrived in eight seconds. [Tests of the factory driver](volte/analysis.md#what-the-publication-result-measures) show why local publication cannot establish that the modem received the announcement.

[Probe 0.18](volte/probe/) is an optional active test on an idle RM-892. It compares the same two IMS status reads before, during and after advertising data and media services. A request could time out or retry. IMS registration and working VoLTE remain unverified.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
