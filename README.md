# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.26](volte/analysis.md#probe-026-on-the-rm-892) opened an IPv4 session on the Lumia 925 RM-892. The modem reported the requested `ims` APN, new profile and an IPv4 address in the runtime read. The IPv4 proxy list was empty. Cleanup passed. IMS registration and VoLTE remain unproven.

**[Probe 0.27](volte/probe/) is an opt-in live test for WP8.1.** It samples one connection three times, compares the assigned addresses with Windows and checks IMS status if the link stays up. See the [decision criteria](volte/analysis.md#probe-027-design). This version has only been tested in emulation. It can interrupt data service, incur charges or leave a temporary profile or connection behind.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
