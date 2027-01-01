# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.38](volte/analysis.md#probe-038-on-the-rm-892) opened the stock call screen. The second phone did not ring. The attempt ended on its own and the probe result was unavailable.

**[Probe 0.39](volte/probe/) opens the last retained test report without dialing.** Use Update to keep the previous local data. Close exits. Keypad starts a separate, optional test of one manually confirmed IP voice request over LTE. Roaming and international charges may apply. Automatic hang-up may fail. [Read the limits](volte/analysis.md#probe-039-design) before use. This build has only run in emulation.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
