# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.9 on the Lumia 925](volte/analysis.md#probe-09-on-the-rm-892) found one common first cellular entry, even for an invented name. [ARM emulation](volte/analysis.md#which-modem-profile-corresponds-to-the-ims-id) shows the stock 925 driver maps the IMS connection ID used in three Singapore 1520 templates to 3GPP profile 2. [Probe 0.10](volte/probe/) checks modem profiles 1 and 2 without changing them.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
