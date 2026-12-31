# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.10 on the Lumia 925](volte/analysis.md#probe-010-on-the-rm-892) found that both 3GPP profiles are populated. Profile 2 is the slot the [S4 driver maps to a known IMS ID](volte/analysis.md#which-modem-profile-corresponds-to-the-ims-id), yet its APN does not exactly match `ims`. [Probe 0.11](volte/probe/) compares the two profiles with modem defaults, LTE attach and the Windows Internet candidate without changing them.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
