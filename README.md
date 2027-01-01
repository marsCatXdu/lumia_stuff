# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

**[Probe 0.41](volte/probe/) adds one optional IMS registration attempt for the 925.** Check reads radio status. A separate warning offers **Try once** if the [0.40 conditions](volte/analysis.md#probe-040-on-the-rm-892) recur. Turning off IMS test mode can affect calls or SMS and persist after reboot. The original value is unknown, so there is no verified undo. [Read the limits](volte/analysis.md#probe-041-design). Registration on hardware remains unverified.

[Probe 0.40](volte/analysis.md#probe-040-on-the-rm-892) stopped before changing the modem. The direct query and Windows could not read IMS test mode. The LTE support flag was set, while registration and cellular voice service were still unknown. Repeating the same check cannot infer the original value. [Source and instructions](volte/probe/).

[Probe 0.39](volte/analysis.md#probe-039-on-the-rm-892) saw no alerting or conversation before its own timer ended the attempt. Further dialing is on hold. The new package has no dialer.

- [Lumia 925 VoLTE project history, probes 0.1–0.41](volte/history.md)
- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
