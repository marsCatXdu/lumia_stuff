# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.34](volte/analysis.md#probe-034-on-the-rm-892) returned Windows access denied before requesting a connection. Both temporary modem profiles were removed. The primary data and route checks passed.

**[Probe 0.35](volte/probe/) observes one ordinary call placed manually in Phone on the Lumia 925 RM-892.** It checks the call mode and end reason without dialing or changing profiles. The [test](volte/analysis.md#probe-035-design) measures current behavior. It does not enable VoLTE. ARM emulation is complete. A handset result is pending.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
