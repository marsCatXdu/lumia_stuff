# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.22](volte/analysis.md#probe-022-on-the-rm-892) found the 925's active IPv4 connection on QMUX 4.19 using profile P1. The other three broadband channels were disconnected. The two active Windows cellular rows formed a direct layer pair.

[Probe 0.23](volte/probe/) compares IMS and messaging status on the connected channel and an idle control. It counts IMS proxy entries on the existing data session. The app makes no connection or profile changes.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
