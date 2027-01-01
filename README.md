# Lumia projects

[Start with the reuse guide](Lumia-Reuse-Guide.md) for the evidence, system requirements, test procedure and recovery steps. The projects below are independent.

**Get the complete kit.** On GitHub select the **wp81-kit** branch, then **Code → Download ZIP**. Extract it to a short local path and run `python verify_kit.py`. The **main** branch contains source. The kit adds the Windows tools, generic phone packages, release history and checksums. See the [artifact catalog](ARTIFACTS.md) for exact versions. The Android sender is distributed as source. [Build it locally](BUILD-AND-TEST.md#sender-server-and-certificate-transfer) or keep the existing installation. Firmware, profiles, signing certificates and pairing material stay private. The setup wizard is inside a second ZIP under pocket/bridge/dist.

## Android notifications on Windows Phone 8.1

[Pocket Bridge](pocket/bridge/Guide/Operations.md) connects an Android notification listener to [Pocket Inbox 0.3.17](pocket/inbox/README.txt) through a private HTTPS relay. Start with **manual sync**. The original setup wizard contains client 0.3.16. Use the separate 1.19 updater for an existing installation. Read [the certificate transfer instructions](pocket/certsend/START-HERE.txt) before trusting a relay root.

## Timer experiments on the 925 and 1020

[Timer analysis](timer/analysis/FINDINGS.md) explains why a shorter trigger can still wait 30 minutes. The 925 showed shorter intervals after a separate system policy change. The 1020 binary comparison passed offline. A complete locked-phone run on the 1020 remains unverified. Start with the [read-only diagnostics](timer/collector/START-HERE.txt). The [trace guide](timer/trace/README.md) covers the controlled test.

[Build and test notes](BUILD-AND-TEST.md) separate source files from packaged tools. Keep phone backups, relay profiles, real logs and personal builds outside the checkout.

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
