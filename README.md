# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.19](volte/analysis.md#probe-019-on-the-rm-892) received eight QMI internal errors. Both notification requests failed, so the app skipped its wait and released both clients.

The [Singapore 925 driver](volte/analysis.md#how-the-rm-892-chooses-a-data-profile) requests a nonpersistent IPv4v6 profile with the placeholder APN value `APN`. [Probe 0.20](volte/probe/) checks the installed driver and up to eight listed profiles without changing them. In the [T-Mobile 925 SIP test](volte/analysis.md#what-the-t-mobile-925-sip-client-does), current access remained Wi-Fi when the previous network was LTE.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
