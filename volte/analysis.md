# Can the Lumia 1520 VoLTE kit work on the 920, 925 or 1020?

**The stock S4 client rejects the Mi 4 service definitions before a SIM or network is involved.** The two generations use different versions of the Qualcomm service description format. Adding carrier profiles alone leaves this incompatibility in place. Whether the phones’ modems can supply the required services remains open.

## The experiment

I compared ten Windows Phone 8.1 images for the Lumia 920, 925 and 1020 with two 1520 images and the [Mi 4 components in the linked kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e). The kit targets Windows 10 Mobile. The factory images establish the original vendor software on these phones. An upgraded handset could carry different files.

The kit’s QMI daemon imports seven functions from `qccium8974.dll`. The S4 version, `qccium8960.dll`, exports all seven names. To test actual behavior, I ran two unmodified ARM functions from the Singapore 925 and UK 1520 clients in a Unicorn emulator. Both 1520 clients were byte-identical, as were all ten S4 clients within their group.

### 1. Can each client interpret the message definitions?

For each entry I called `qmi_idl_get_message_c_struct_len` and compared the result with the size obtained by independently following the descriptor pointers. A match requires success and the correct size.

| Source of service table | IDL library version | S4 client matches | 1520 client matches |
|---|---:|---:|---:|
| 925 radio library, IMS settings | 4 | 37/37 | 37/37 |
| 1520 radio library, IMS settings | 6 | 0/92 | 92/92 |
| 1520 radio library, IMS application status | 6 | 0/14 | 14/14 |
| Mi 4 QMI daemon, IMS settings | 6 | 0/94 | 94/94 |

Every failed lookup returned `-48`, which [Qualcomm defines](https://github.com/qualcomm/qmi-framework/blob/9cd3155405e5985e8e06071c998ed1c650fdde60/include/qmi_idl_lib.h#L30) as `QMI_IDL_LIB_UNRECOGNIZED_SERVICE_VERSION`. The version is a field of the [host service object](https://github.com/qualcomm/qmi-framework/blob/9cd3155405e5985e8e06071c998ed1c650fdde60/include/qmi_idl_lib_internal.h#L158-L169). It does not identify the modem’s advertised protocol version. The Mi 4 table has 39 requests, 39 responses and 16 indications. All 94 share one version check.

### 2. Can each client encode the same request?

I used `qmi_idl_message_encode` on IMS settings service `0x12`, [configuration indication registration](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L2535) request `0x002A`, with only the SIP configuration flag enabled. Both clients produced the same four-byte payload `10 01 00 01` using the 925 definition. With the 1520 and Mi 4 definitions the 1520 client produced the same bytes again. The S4 client returned `-48` in both cases. No request left the emulator.

**Implication.** A newer user-mode QMI implementation can encode at least one shared request for both generations. Its compatibility with the 8960 kernel drivers, modem, radio library and audio stack still needs independent testing.

## What else differs

| Component | 920, 925 and 1020 | 1520 |
|---|---|---|
| IMS settings in `WMRil.dll` | 15 requests, 15 responses, 7 indications | 38 requests, 38 responses, 16 indications |
| [VoIP and IP call settings](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L3410-L3454) | VoIP `0x24/29` present. QIPCALL `0x36/37` absent | Both pairs present |
| IMS application status service `0x21` | No matching table located in the selected radio DLL | Five requests including registration and service status |
| Kit support libraries | No matching `qcsium` or `qcdiaglogging` DLLs in MainOS inventory | Both present. The UK build exports every checked Qualcomm symbol required by the kit |
| Singapore postpaid APNs for 525-01, 525-03 and 525-05 | The three SG builds list data profiles for Singtel, M1 and StarHub without a literal `ims` APN | Both SG and UK stock provisioning databases include `ims` for all three |

The Singapore 920, 925 and 1020 share byte-identical `WMRil.dll`, `qccium8960.dll` and `qcmbb8960.sys`. Their modem software files have different hashes. The T-Mobile 925 has an extra Movial IMS service and a `wmril_tmo_wifi_call` build marker. Its radio library has the same limited service tables. These findings establish Wi-Fi Calling integration. They leave cellular voice support unresolved.

The Singapore 925 has a 769-byte profile record under `/pdp_profiles/consl_profiles/profile1`. The 1520 uses a 783-byte record at `/pdp_profiles/profile1`. Reusing the 1520 modem configuration wholesale would assume identical record layouts and device settings. The images contradict that assumption.

## Next measurement on a Lumia 925

Start on Windows Phone 8.1 with the [read-only RM-892 probe](probe/). Compare the DMS control with the IMS settings and IMSA results. If all lookups fail, access to the radio transport is still unresolved.

An independent cross-check is possible on Linux. The [Lumia 925 Linux project](https://github.com/karlsjo/lumia925-linux/commit/56c57da767e6e667162c15490760c7872191054f) reports successful modem communication. Its [QMI tool](https://github.com/karlsjo/lumia925-linux/blob/6366d89194d9190a6eae812ce9981c36d3a4c496/modem/tools/qmux.py#L45-L51) prints the modem service list in decimal. Check for 18 (IMS settings) and 33 (IMS application status) and compare with the services visible over QRTR. A missing entry on one transport is inconclusive. If exposed, test the [read-only registration and service queries](https://www.freedesktop.org/software/libqmi/man/latest/qmicli.1.html) and record supported, unsupported or currently unregistered separately. A valid unregistered response would already demonstrate a working interface.

IMS registration, carrier acceptance and two-way LTE call audio each require separate on-device verification.

## Factory image record

| Sample | Type | Product | Firmware | MainOS package | Radio DLL SHA-256 prefix |
|---|---|---|---|---|---|
| 920 SG | RM-821 | 059Q8Z6 | 3051.50009.1424.0031 | 8.10.12393.890 | ba6558c9 |
| 925 SG | RM-892 | 059T0B9 | 3051.50009.1424.0018 | 8.10.12393.890 | ba6558c9 |
| 1020 SG | RM-875 | 059T655 | 3051.50009.1424.0016 | 8.10.12393.890 | ba6558c9 |
| 920 DE | RM-821 | 059S250 | 3051.50009.1451.1 | 8.10.14234.375 | ba6684e0 |
| 925 TW CHT | RM-892 | 059X1C5 | 3051.50009.1451.1 | 8.10.14234.375 | ba6684e0 |
| 1020 FR SFR | RM-875 | 059V174 | 3051.50009.1451.1004 | 8.10.12393.890 | ba6684e0 |
| 920 US AT&T | RM-820 | 059L848 | 3051.50009.1425.2001 | 8.10.12393.890 | b191e56e |
| 925 US AT&T | RM-893 | 059T0B7 | 3051.50009.1425.2001 | 8.10.12393.890 | b191e56e |
| 1020 US AT&T | RM-877 | 059S9T1 | 3051.50009.1451.1 | 8.10.14226.359 | ba6684e0 |
| 925 US T-Mobile | RM-893 | 059S5C4 | 3051.50009.1451.0 | 8.10.14226.359 | 69807625 |
| 1520 SG | RM-937 | 059V2J7 | 02540.00019.15235.40020 | 8.10.14226.359 | d21f0c1f |
| 1520 GB | RM-937 | 059V4K1 | 02540.00019.15236.45006 | 8.10.14234.375 | 71dd0844 |

I used HTTP ranges from [LumiaDB](https://lumiadb.com/developers), followed FFU block descriptors, GPT and the MainOS NTFS file table, and verified 9,970 retrieved 128 KiB blocks against the images’ embedded SHA-256 tables. These checks confirm consistency with the supplied tables. I did not validate the vendor certificate chain or download every block. Package versions above come from the internal MainOS manifest, cross-checked with `buildinfo.xml`. Some archive labels differ.

The SYSTEM hive selected `WMRil.dll` in all twelve samples. The scan checked 32-bit service objects, their counts, sorted message IDs and table pointers. This identifies compiled definitions. A definition does not establish that a driver calls it or the modem implements it. Emulation supplied only memory and C runtime operations for the tested functions. It did not boot Windows, run the entire IMS service, emulate the modem or contact a carrier.
