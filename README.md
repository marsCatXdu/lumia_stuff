# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.27](volte/analysis.md#probe-027-on-the-rm-892) confirmed that the Lumia 925 RM-892 modem reported distinct addresses for the ordinary and `ims` connections. Windows listed only the ordinary address on eligible cellular interfaces. The modem supplied no IPv4 proxy or proxy name. The [factory driver replay](volte/analysis.md#how-the-925-reports-a-link-to-windows) shows a separate Windows completion step before link up.

**[Probe 0.28](volte/probe/) checks an IPv4-only temporary profile.** The [factory selector](volte/analysis.md#profile-selection-before-windows-activation) reused this profile in the modeled IPv4 case. The app still uses one direct modem connection. Windows activation and VoLTE remain unresolved. This opt-in WP8.1 test has only run in emulation. It can interrupt data service, incur charges or leave a profile or connection behind.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
