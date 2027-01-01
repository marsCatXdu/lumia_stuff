# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.28](volte/analysis.md#probe-028-on-the-rm-892) confirmed that the RM-892 modem accepted a temporary IPv4-only profile. Windows still had no matching address on the sampled cellular interfaces. The IPv4 proxy list stayed empty and IMS registration is unknown.

**[Probe 0.29](volte/probe/) is read-only.** The [original driver in ARM emulation](volte/analysis.md#why-a-matching-p6-is-insufficient) can prepare a change to a second profile family even when the IPv4 profile matches. This WP8.1 build checks what the modem exposes before any Windows activation. It has only been tested in emulation.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
