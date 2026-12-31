# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.15](volte/analysis.md#probe-015-on-the-rm-892) matched the Lumia 925's installed radio driver, QMI client and Windows radio proxy to the SG factory files. In [ARM emulation](volte/analysis.md#outgoing-voice-from-windows-to-qmi), the 925 driver rejected the extended Windows dial format, but its QMI client reproduced a synthetic 1520 LTE voice request byte for byte. [Probe 0.16](volte/probe/) checks the modem image and asks about supported fields without dialing. IMS registration and live VoLTE remain unverified.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
