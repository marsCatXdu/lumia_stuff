# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

**[Probe 0.40](volte/probe/) can request IMS registration on an idle Lumia 925.** Start with Check. A separate confirmation lets the 925 disable its own IMS test mode when two checks establish the original value. This can affect service and persist after reboot. [Read the conditions and limits](volte/analysis.md#probe-040-design). The ARM tests use simulated modem replies. Registration on the phone remains unverified.

[Probe 0.39](volte/analysis.md#probe-039-on-the-rm-892) saw no alerting or conversation before its own timer ended the attempt. Further dialing is on hold. The new package has no dialer.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
