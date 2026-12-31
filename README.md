# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.12 on the 925](volte/analysis.md#probe-012-on-the-rm-892) found the P1 data entry and no matching Windows IMS entry. P2's role remains unknown. In [ARM emulation](volte/analysis.md#can-the-factory-radio-driver-handle-the-voice-switch), the factory 925 radio driver rejected the IMS voice switch before modem submission. The 1520 driver reached the QMI helper. [Probe 0.13](volte/probe/) compares Windows and modem reads on the installed firmware. IMS registration remains unknown.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
