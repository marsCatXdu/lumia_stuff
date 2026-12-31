# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

The S4 client rejects the Mi 4 IMS definitions with error `-48`. The 1520 client handles both generations of definitions in the tested functions. [Probe 0.4 on a Lumia 925](volte/analysis.md#probe-04-with-working-mobile-data) showed working mobile data, a 3GPP voice domain and no usable IMS registration result. The [Mi 4 voice request](volte/analysis.md#what-the-mi-4-daemon-does-with-these-replies) matched a selector the 925 previously rejected. Probe 0.5 compares that selector with a working control and measures SMS service readiness.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.
