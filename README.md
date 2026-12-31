# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.16](volte/analysis.md#probe-016-on-the-rm-892) matched the Lumia 925's modem file to the Singapore factory image. The modem rejected the field queries even for known working features. LTE voice support remains unresolved.

[Probe 0.17](volte/probe/) is an **optional active test** for an idle RM-892. It temporarily advertises an IMS data service and checks whether the modem sends a request. An unanswered request may time out or retry. The [driver tests](volte/analysis.md#does-the-modem-ask-windows-for-an-ims-connection) use synthetic traffic. IMS registration and working VoLTE remain unverified.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
