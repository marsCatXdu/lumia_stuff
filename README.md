# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.18](volte/analysis.md#probe-018-on-the-rm-892) found Q3 on both IMS status reads in all four phases. The phone added and removed both host service names cleanly. No packet arrived. Delivery of the announcements to the modem remains unknown.

[Probe 0.19](volte/probe/) tests two temporary notification requests from the 1520 radio driver. [ARM tests](volte/analysis.md#what-the-1520-initializers-actually-check) show why a successful initializer can conceal a QMI error. The [factory templates](volte/results/provisioning.csv) do not establish the phone’s active settings.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
