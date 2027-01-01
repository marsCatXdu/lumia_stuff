# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.31](volte/analysis.md#probe-031-on-the-rm-892) verified a pair of temporary IPv4 `ims` modem profiles. [0.33](volte/analysis.md#probe-033-on-the-rm-892) verified that a bound socket could select an idle cellular interface and switch back. No secondary Windows address has been demonstrated.

**[Probe 0.34](volte/probe/) requests one Windows-managed IPv4 data connection on a spare Lumia 925 RM-892.** It checks the address, local bind, proxy counts and cleanup in one run. This build has only run in emulation. Charges, service disruption and persistent profile changes are possible. [Activation risks and limits](volte/analysis.md#probe-034-design) apply. It does not register for IMS or dial.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
