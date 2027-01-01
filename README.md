# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

**We stopped the VoLTE project on 1 January 2027 without completing a call.** We compared firmware for all three models. The live tests used one Lumia 925 (RM-892) running Windows Phone 8.1.

**What worked.** We built Lumia QMI Probe, identified the active LTE data connection and [opened a second IPv4 session](volte/analysis.md#probe-027-on-the-rm-892) on the `ims` access point. The modem [accepted an IP voice dial request](volte/analysis.md#probe-039-on-the-rm-892) in 31 ms. The other phone never rang.

**What was still missing.** We could not confirm registration with the carrier’s IP Multimedia Subsystem (IMS) or establish that cellular voice service was available. The Windows app also lacked a verified route to the carrier’s IMS proxy. Call connection and two-way audio over LTE remain unproven.

[Probe 0.40](volte/analysis.md#probe-040-on-the-rm-892) was the last reported handset run. It left the IMS setting unchanged. The final build, [0.41](volte/analysis.md#probe-041-design), added an optional registration request. It passed offline tests. We have no handset result for 0.41.

- [Lumia 925 VoLTE project history, probes 0.1–0.41](volte/history.md)
- [Archived WP8.1 probe source and build instructions](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

Firmware and extracted binaries stay outside Git.
