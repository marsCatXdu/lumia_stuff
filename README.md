# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.31](volte/analysis.md#probe-031-on-the-rm-892) verified two temporary IPv4 `ims` profiles together on the Lumia 925. Both modem views passed the cleanup checks. [ARM replay](volte/analysis.md#where-the-fallback-indices-come-from) traced the driver's fallback indices to its own startup allocations.

**[Probe 0.32](volte/probe/) tests local Windows interface selection on a spare WP8.1 RM-892.** It checks the ordinary LTE address and a second, idle interface with local UDP sockets. It sends no packets and requests no profile changes or connections. This version has only run in emulation. [Windows activation, proxy discovery and IMS registration remain open](volte/analysis.md#probe-032-design).

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
