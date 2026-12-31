# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.7 on the Lumia 925](volte/analysis.md#probe-07-on-the-rm-892) found IMS and IMSA 1.0 on IPC node 0. Registration remains unknown. [Mi 4 callback tests](volte/analysis.md#what-happens-after-the-mi-4-servers-accept-a-request) identified the Windows connection selectors used for a synthetic IMS data request. [Probe 0.8](volte/probe/) checks candidate selection and IPC notifications without connecting or registering a service.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
