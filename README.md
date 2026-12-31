# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.20](volte/analysis.md#probe-020-on-the-rm-892) found the same IPv4v6 placeholder on P2 through P5. The [Singapore 925 firmware](volte/analysis.md#four-broadband-adapters-on-the-rm-892) defines four broadband adapters. In ARM emulation the driver selected modem instances 16 through 19. The live profile-to-adapter mapping remains unknown.

[Probe 0.21](volte/analysis.md#probe-021-on-the-rm-892) saw two cellular rows up and one with an IPv4 default route. Its endpoint filter missed three targets in an ARM replay of the 925 client. Only instance 16 was queried on the phone.

[Probe 0.22](volte/probe/) checks the four transport and instance pairs separately and counts direct relationships between Windows cellular layers. It leaves connections and profiles untouched.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
