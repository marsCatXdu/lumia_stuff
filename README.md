# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

[Probe 0.8 on the Lumia 925](volte/analysis.md#probe-08-on-the-rm-892) found IMSA on IPC node 0. The two Mi 4 host services were absent from that snapshot. Windows returned a connection candidate for every test name, including the invented one. [Probe 0.9](volte/probe/) compares which entries Windows chose without acquiring a connection. [ARM tests](volte/analysis.md#testing-a-host-request-and-reply-in-the-vm) exercise simulated data and media requests through the host transport.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
