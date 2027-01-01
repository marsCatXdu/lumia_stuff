# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.25](volte/analysis.md#probe-025-on-the-rm-892) reproduced the 0.24 IPv6 failure on the Lumia 925 RM-892 with the embedded call type selected. Start returned Q14 and internal reason 204 in 15 ms. Profile cleanup passed. The cause, carrier acceptance and IMS registration remain unknown.

**[Probe 0.26](volte/probe/) is an opt-in live test for WP8.1.** It requests one IPv4 connection using the same dual-stack profile settings. See the [comparison and stopping criteria](volte/analysis.md#probe-026-design). The app has only been tested offline. It can interrupt data service, incur charges or leave a temporary profile or connection behind. It does not enable VoLTE.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
