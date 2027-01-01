# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.29](volte/analysis.md#probe-029-on-the-rm-892) read all twelve 3GPP2 profiles on the RM-892 test channel. None matched the pinned driver's IPv4 `ims` criteria. [ARM replay](volte/analysis.md#replaying-more-than-one-data-system) showed why this can cause a Windows activation to attempt a fallback profile modification even on LTE.

**[Probe 0.30](volte/probe/) is an optional live profile test on a spare WP8.1 RM-892.** It requests one temporary secondary profile with a dummy APN, checks its independent label and tries to remove the new entry. No connection or call is requested. This build has only run in emulation. Data service could be interrupted or a profile left behind. Windows activation, proxy discovery and IMS registration remain unresolved.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
