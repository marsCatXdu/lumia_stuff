# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.35](volte/analysis.md#probe-035-on-the-rm-892) captured an outgoing call attempt from the stock Phone app. The second phone never rang. The user ended the attempt. No IP voice conversation was observed.

**[Probe 0.37](volte/probe/) accepts international destinations for a single manually confirmed LTE call.** Save the receiving phone with `+`, the country code and the rest of the international number. The spare Lumia 925 RM-892 still needs Singapore home LTE. International charges may apply. The normal Phone controls may be absent and automatic hang-up may fail. [Read the limits](volte/analysis.md#probe-037-design) before use. This build has only run in emulation. IMS registration remains unverified.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
