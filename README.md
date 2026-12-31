# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.24](volte/analysis.md#probe-024-on-the-rm-892) created and verified an IMS profile on the Lumia 925 RM-892. The modem returned an unspecified failure (Q14, 2/204) on connection start. The temporary profile was removed and browsing worked before and after. Carrier acceptance and IMS registration remain unknown.

**[Probe 0.25](volte/probe/) is an opt-in live test for WP8.1.** It adds the embedded data call type found in a [factory driver experiment](volte/analysis.md#probe-025-design) to one IPv6 Start request. This version has only been tested offline. It can interrupt data service, incur charges or leave a temporary profile or connection behind. It does not enable VoLTE.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
