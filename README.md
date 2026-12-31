# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.23](volte/analysis.md#probe-023-on-the-rm-892) found the same IMS errors on the active Internet channel and an idle control. The phone reported no IPv4 proxy addresses or proxy names on P1. IMS registration is still unknown.

**[Probe 0.24](volte/probe/) is an opt-in live experiment for the WP8.1 Lumia 925 RM-892.** It requests a temporary modem profile, attempts one IPv6 connection to `ims`, checks for proxy information and attempts cleanup. It has passed [offline tests](volte/analysis.md#probe-024-design) only. Data disruption, charges and incomplete cleanup are possible. It does not register for IMS or enable VoLTE.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
