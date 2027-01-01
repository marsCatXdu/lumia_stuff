# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

**[Probe 0.39 on the Lumia 925](volte/analysis.md#probe-039-on-the-rm-892)** received a modem acknowledgement for an explicit IP voice request. The probe saw no alerting, conversation or IP voice record on LTE before it requested End at its 15-second limit. The terminal reason cannot explain the stalled setup.

**Pause dial tests.** The next milestone is evidence of IMS registration and voice service on the 925. [Last test](volte/probe/) reads the retained result without dialing. Use Close to exit.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
