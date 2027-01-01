# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.30](volte/analysis.md#probe-030-on-the-rm-892) created, verified and removed a labeled 3GPP2 profile with a dummy APN. [Offline Windows tests](volte/analysis.md#saving-a-cellular-connection-in-windows) show that adding a connection can reach registry storage and that a single failed profile lookup can lead to a fallback write.

**[Probe 0.31](volte/probe/) is an optional live test on a spare WP8.1 RM-892.** It checks whether two temporary IPv4 `ims` profiles can coexist, then tries to remove them. It requests no connection or call. Only ARM emulation has been tested for this version. Service interruption or leftover profiles are possible. A usable Windows IMS data path, proxy discovery and registration remain unresolved.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
