# Lumia projects

Experiments and development tools for older Nokia Lumia phones.

## [VoLTE on the Lumia 920, 925 and 1020](volte/)

Can the [Lumia 1520 VoLTE kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE) work on Snapdragon S4 devices? The first tests cover twelve Windows Phone 8.1 firmware images and two Qualcomm client libraries running under ARM emulation.

The S4 client rejects the Mi 4 IMS service definitions with error `-48`. The 1520 client handles both generations of definitions in the tested functions. The [RM-892 handset test](volte/analysis.md#rm-892-handset-results) saw LTE service and a positive IMS voice support flag. The reported voice domain was 3GPP. Neither route returned a usable IMS registration result. The stock 925 radio DLL checks a separate [SMS transport](volte/analysis.md#the-925-ims-status-command), which probe 0.4 now measures.

- [Build and run the WP8.1 Lumia 925 probe](volte/probe/)
- [Findings and limitations](volte/analysis.md)
- [Replay the ARM tests](volte/README.md#replay-the-arm-experiment)
- [Reproduce the firmware survey](volte/README.md#reproduce-the-firmware-survey)
- [Measurement data and firmware references](volte/results/)

A working VoLTE call on these S4 phones remains unverified. Firmware and extracted binaries stay outside Git.

## [One-minute background sync on the Lumia 925](timer/)

Windows Phone 8.1 development tools for measuring gaps between background task starts and reading a single timer setting. The tests use synthetic data. Screen-off delivery needs a handset test.
