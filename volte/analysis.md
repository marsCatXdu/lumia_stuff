# Can the Lumia 1520 VoLTE kit work on the 920, 925 or 1020?

**The stock S4 client rejects the Mi 4 service definitions before a SIM or network is involved.** The two generations use different versions of the Qualcomm service description format. Adding carrier profiles alone leaves this incompatibility in place. Whether the phones’ modems can supply the required services remains open. A separate [host service experiment](#testing-the-mi-4-service-names) shows that the 925 IPC directory can represent both donor service names.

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

## RM-892 handset results

One Lumia 925 running WP8.1 build 8.10.12393.890 produced the following [probe 0.2](https://github.com/marsCatXdu/lumia_stuff/tree/7823e70468e53561449f2291933791b61deba181/volte/probe) results. The firmware revision, SIM provisioning and carrier remain unverified. This is a single snapshot.

**LTE was available. NAS reported support for IMS voice, while the LTE voice domain was 3GPP. IMS registration is unknown.** The [system information fields](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/network_access_service_v01.h#L9238-L9261) report support and domain separately. In the [voice domain enumeration](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.NasLteVoiceDomain.html), IMS is 1 and 3GPP is 3. There was no call trace to establish fallback or call completion.

| Query, hexadecimal ID | Observed result |
|---|---|
| DMS revision 23, NAS system info 4D, WDS packet status 22 | All three succeeded. The 0.2 dialogs did not show the packet state |
| NAS 4D fields 14, 21, 29, 2A | LTE 2, voice support 1, IMS voice support 1, voice domain 3 |
| NAS IMS preference 73, VOICE and WDS supported messages 1E | Q71 on each |
| VOICE Get Config 41, voice domain selector 18 | Q1. No preference value |
| IMS SIP 25, registration manager 26, VoIP 29, QIPCALL 37 | Q3, Q3, Q3, Q213 on both 0.0 and 1.16 |
| IMSA registration 20 and services 21 | Q3, Q3 on both routes |
| IMS and IMSA supported messages 1E | Q213 on both primary services. The alternate codes were hidden in 0.2 |

All 23 requests produced valid result fields. Three succeeded and 20 failed at the QMI level. The four primary IMS reads and two primary IMSA reads each returned exactly seven bytes, enough for the result alone. The older 0.1 log corroborates NAS 4D success and the two Q71 capability errors. The two alternate capability queries must have failed given the success total, but their exact errors cannot be recovered from the screens.

DMS, NAS, VOICE and WDS each listed six endpoints and used 1.16. IMS and IMSA each listed seven and used 0.0 and 1.16. These are transport and instance numbers. The factory client uses IPC and QMUX respectively for the two routes. Changing routes did not resolve any of the six shared failures. The service implementations behind the routes may be shared.

[Protocol errors](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html) 1, 3 and 71 mean malformed message, internal error and invalid command. These are local interface results. They give no SIP response or evidence of carrier rejection. Q213 remains unclassified. An absent IMS request in the 925 host table produced [IDL error −43](https://github.com/qualcomm/qmi-framework/blob/9cd3155405e5985e8e06071c998ed1c650fdde60/include/qmi_idl_lib.h#L22-L31) under emulation. Its low byte is 213, but its 16-bit representation is 65493. The probe reads a 16-bit error. There is no evidence that this handset's server truncates to one byte.

### Cross-check with the factory software

The [ARM layout tests](probe/tests/test_idl.py) encode synthetic NAS 4D responses using both `WMRil.dll` and `qcmbb8960.sys` from 925 SG. Both encode the four displayed fields identically. Both encode the same four-byte voice domain selector. NAS 73 occurs in the radio DLL, while the broadband driver table ends at 71. The driver's WDS table omits 1E and includes 22 and 2D. A supported-messages query can fail even when ordinary queries work.

The factory full configuration for each of 925 SG and 1520 SG contains a single zero byte for `voice_domain_pref`. The update file omits that path on 925 SG and includes zero on 1520 SG. These [factory files](results/sha256.csv) establish neither the live preference nor which values are safe to change. Both reference modem images declare encrypted payloads. Their internal request tables remain unverified.

### Probe 0.3 voice and data controls

[Version 0.3](https://github.com/marsCatXdu/lumia_stuff/tree/ab22041c3adf2f036f4a3d14dbd231385d1b89ac/volte/probe) returned **31 valid QMI results and five successes**. The five were DMS 23, NAS 4D and 34, VOICE 41 with the TTY selector alone, and WDS 22. All IDs in this section are hexadecimal. QMI results and displayed fields are decimal.

| Measurement | Observed result | Interpretation |
|---|---|---|
| NAS 4D, 73, 34 | OK, Q71, OK. LTE 2, V/I/D 1/1/3, SMS unknown, Svc 2 | The LTE support flags and domain repeated. [Svc 2](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.NasServiceDomainPreference.html) permits both circuit and packet service. Actual attachment and the voice preference remain separate questions |
| VOICE 41 domain, TTY, both | Q1, OK, Q1. Only TTY alone returned a TTY field | Both tested requests containing the domain selector failed. The command itself works. No preference was obtained |
| WDS 22, 2D | OK with Link 1, then Q15 | The queried client reported [disconnected](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsConnectionStatus.html) and [out of call](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html). Working mobile data was unconfirmed during 0.3. The independent browsing check applies to 0.4 only. This run says nothing about an IMS APN or its proxies |
| IMS 25, 26, 29, 37, 31, 34 | Q3, Q3, Q3, Q213, Q3, Q3 on both routes | All five earlier settings reads failed internally. The newer QIPCALL read returned a different error |
| IMSA 20, 21 | Q3, Q3 on both routes | Registration and voice availability are still unknown |
| Supported messages 1E | Q71 for VOICE and WDS. Q213 for IMS and IMSA on both routes | A negative capability query alone is insufficient to discard a service |

The two VOICE comparisons used the same client. The presence of selector 18 predicts both failures in this run. A build-specific restriction or an unsupported field could explain it. A Q1 result cannot establish that the stored voice preference is zero. Rewriting radio settings or copying a donor profile on this basis would be premature.

### The 925 IMS status command

The [pinned 925 SG and 1520 GB radio libraries](replay/inputs.json) have different paths for the Windows IMS status command. The offsets below are image-relative addresses for those exact DLLs.

* In the 925, `GetIMSStatusClass::Execute` calls `GetWMSIMSStatus` at 0x226A0. The helper at 0x22928 requests message 0x48 with an empty body and a 20-byte decoded reply. Internal service selector 2 passes through the dispatch table at 0x6CDE to `GetSMSService` at 0x84E8. The raw [WMS service](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L2832-L2873) is 0x05. Its parser at 0x22A00 checks the transport type, registration and SMS format.
* In the 1520, the corresponding routine at 0x2AC74 calls both `GetIMSSettingsService` at 0xA71C and `GetIMSApplicationService` at 0xA860. Its host IMS status implementation cannot be assumed on the 925.

The [offline test](probe/tests/test_wms.py) runs the 925 Qualcomm decoder, then the original Windows helper and parser under Unicorn. It supplies a synthetic reply at the synchronous request boundary, with no SIM, IPC, driver or network access. It does not execute the enclosing command's UICC checks. The following are simulations, separate from the phone observations.

| Synthetic WMS 48 reply | 925 parser result |
|---|---|
| Registered, IMS, 3GPP capability | Success, registered, SMS format 1 |
| Registered, IMS, 3GPP2 capability | Success, registered, SMS format 2 |
| Explicitly unregistered, IMS transport present | Success, unregistered |
| Registration omitted, IMS transport present | Success with a zero registration output. The probe preserves the omission as `?` |
| Transport omitted, with or without registration | Error 0x81000001 in both cases |
| Failure Q52 | 0x81000047, `RIL_E_NOTREADY`. Both caller outputs unchanged |
| Failure Q53 (control) | 0x81000013, `RIL_E_NONETWORKSVC`. Both caller outputs unchanged |

The test also runs the error name lookups at 0xE8728 and 0xE8C60. The first identifies Q52 as `QMI_ERR_DEVICE_NOT_READY_V01` and Q53 as `QMI_ERR_NETWORK_NOT_READY_V01`. This distinction agrees with the [protocol definitions](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html). The helper does not identify which prerequisite was missing.

### Probe 0.4 with working mobile data

A fresh web page loaded with Wi-Fi disabled during the [0.4 test](https://github.com/marsCatXdu/lumia_stuff/tree/d8a988a638f7049d698c2fbc76e7ce6be8f95b86/volte/probe). Five of nine reads succeeded. The other four returned QMI errors, giving exit code 1. The [regression case](probe/tests/test_status.py) reconstructs the displayed values with synthetic fields. It contains no device log.

| Read | Observation | What it establishes |
|---|---|---|
| NAS 4D and 24 | LTE 2, V/I/D 1/1/3, SMS unknown. Net 1, CS/PS 1/1 | Registered, both attachment flags set. The reported LTE voice domain remains 3GPP despite positive support flags. Neither flag establishes call completion |
| WDS 22 and 85 | Link 1, Attach=ims 0, IP 0, OTA 1 | The fresh WDS client's disconnected state coexisted with working mobile data. The [LTE attach context](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L9940-L9974) reported IPv4 and an over-the-air attach. The APN differed from the literal `ims`. A separate IMS bearer is still possible |
| WMS 48, 4A, 51 on 1.16 | Q52, Q52, OK | Device not ready on the two messaging status reads. No usable LTE SMS preference on the third. Registration and transport are unknown |
| IMSA 20 and 21 on 0.0 | Q3, Q3 | Both queries still returned internal errors. No registration, voice availability or voice RAT value |

**The browser provides a positive control for cellular data only.** We have no SIP response, no indication of carrier rejection and no verified LTE call. Version 0.4 omitted the earlier VOICE and IMS settings requests. Version 0.5 repeated them.

### What the Mi 4 daemon does with these replies

The [donor test](probe/tests/test_donor.py) runs four original Thumb request builders and their callbacks from the [pinned Mi 4 daemon](replay/inputs.json). It intercepts the asynchronous send and records delivery to a substitute consumer. The 1520 client runs the Mi 4 message definitions in a separate address space. The replies below are synthetic, based on the 0.2 and 0.3 result codes. Positive controls exercise the same callback with a usable field. The experiment performs no radio I/O.

| GET | Builder / callback RVA | Result in emulation |
|---|---|---|
| VOICE 41 | 0x668C / 0x6560 | Encodes `18 01 00 01`, exactly the domain request in 0.3. Q1 and a successful TTY-only reply both produce no delivery. A successful reply with a valid domain reaches the consumer |
| NAS 73 | 0x1740 / 0x163C | Q71 produces no delivery. A successful IMS preference reply reaches the consumer. The donor also submits a NAS indication registration before the GET. That send was intercepted. The phone probe omits it |
| IMS VoIP 29 | 0x3C20 / 0x3AC8 | The callback passes the decoded failure onward with error 3 intact |
| IMS QIPCALL 37 | 0x4080 / 0x3F28 | The callback passes the decoded failure onward with error 213 intact. The test does not assign a meaning to 213 |

Even with a compatible host encoder, the tested Mi 4 path gets no voice preference from a Q1 response. A TTY-only success cannot supply the missing field. This experiment stops at callback delivery. It does not establish that the complete daemon needs this preference to register or that the modem cannot support VoLTE.

### Probe 0.5 on the RM-892

The [0.5 handset run](https://github.com/marsCatXdu/lumia_stuff/tree/c0b02086660c66c1579588e0e466bee6333c5f16/volte/probe) returned 13 valid results. Five succeeded. The visible values match the [synthetic test case](probe/tests/test_controls.py) prepared before the run. That fixture models the display and does not contain a phone log. The browsing control was explicitly confirmed for 0.4. No additional browsing check is assumed here.

| Observation | Interpretation |
|---|---|
| LTE 2, V/I/D 1/1/3, Net/PS 1/1 | Registered and packet attached. The reported LTE voice domain remains 3GPP |
| NAS 4D/24/73 OK/OK/Q71 | No usable IMS preference or preference RAT |
| VOICE 41 domain / TTY Q1/OK, T field 1 | The Mi 4 selector still fails while the TTY selector works on that client. Domain preference is unknown |
| IMS 29/37 on 0.0 Q3/Q213 | Neither VoIP settings nor the VoLTE flag were obtained |
| WMS 5C, 48, 4A, 5C on 1.16 OK, Q52, Q52, OK | Both [5C readiness samples](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_messaging_service_v01.h#L4027-L4076) were 1. The SMS subsystem reported itself ready for 3GPP requests before and after two device-not-ready errors |
| IMSA 20/21 on 0.0 Q3/Q3 | Both registration and voice service status remain unknown |

A general SMS startup delay is a weaker explanation for Q52. Two samples cannot exclude a brief transition, and readiness for 3GPP SMS says nothing about actual SMS delivery or IMS voice. There is no evidence here of a specific carrier rejection.

### What Windows receives

The [radio test](probe/tests/test_ril.py) executes original ARM code from the pinned Singapore RM-892 and UK RM-937 images. It runs service initialization and status handlers, capturing the data passed to the Windows result or notification boundary. Driver and service lookup, client open, OS allocation, a synthetic ISIM app handle and transport responses are modeled. The original Qualcomm libraries decode synthetic QMI replies. The 1520's additional settings reads are assumed successful with no optional fields. No subscriber data is used.

The [service bits](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapitypes.h#L1870-L1881) are 1 for SMS and 2 for voice. The [status layouts and validity flags](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapitypes.h#L5076-L5125) distinguish an omitted mask from a valid zero. The later SDK is a layout reference. The values below come from the two firmware samples.

| Executed routine | Synthetic input | Captured outcome |
|---|---|---|
| 925 command at 0x225BC | WMS 48, Q52 | Error 0x81000047 without a status record |
| 925 command at 0x225BC | WMS 48, registered IMS, either SMS format | 24 bytes, service mask 1, format 1 or 2 |
| 925 notification at 0xCC274 | WMS 49, registered IMS, either SMS format | Notification 0x10000124, 24 bytes, service mask 1 |
| 925 command and notification | Explicitly unregistered | Available-services field omitted on both paths |
| 1520 command at 0x2AC74 | IMSA 21, Q3 | Error 0x81000001 before settings reads |
| 1520 command at 0x2AC74 | Full voice service, cellular RAT, SMS omitted | 540 bytes, service mask 2, Windows IMS system type 2 |
| Same 1520 command | Full SMS only / full SMS and voice | Masks 1 / 3 |
| Same 1520 command | Voice status 0 or 1 alone | Valid service mask 0 in both controls |

The 925 IMS initializer at 0xA4FF0 returned after a successful client open in this experiment. The 1520 settings initializer at 0xD7460 requested [user configuration indications](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L2554-L2574) with service 12 message 2A. Its separate IMS application initializer at 0xD6300 registered handlers for 24 and 25 and requested events with service 21 message 22. Encoding the captured request with the 1520 client gave `11 01 00 01 12 01 00 01`. The 1520 command subsequently requested service status and user settings, adding SMS settings only for full SMS service. The settings and application routines subscribe to notifications and query status. They do not initiate a carrier SIP registration.

**Clearing Q52 alone would still leave a voice reporting gap in both tested 925 paths.** That conclusion is limited to these Windows routines. It cannot exclude autonomous modem call selection or a separate host implementation. For the 1520 code, feeding in the same Q3 seen on the handset also prevented a status report. Substituting a reporting routine alone cannot supply the missing modem result.

### Probe 0.6 event experiment

[Version 0.6](https://github.com/marsCatXdu/lumia_stuff/tree/fe84a333f312e5a08b27b667c7f7b60b98f2247b/volte/probe) listens for IMSA registration and service events on a fresh client. The [older IMSA definition](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.h#L237-L269) describes per-client notification settings. The probe selects registration and service events (10 and 11) and omits the later handover field (12). The [event tests](probe/tests/test_events.py) feed synthetic indications through the 925 client into the built app and independently verify the layouts with the 1520 decoder. The VM tests demonstrate that the client can deliver these event bytes without a 1520 driver. They do not establish that the 925 modem will accept the subscription or generate an event.

### Probe 0.6 on the RM-892

**Both subscription requests failed before the listening window.** NAS still showed LTE 2 and V/I/D 1/1/3. The three IMSA requests on each route produced the same result.

| Transport.instance | Registration 20 | Service 21 | Subscribe 22 | Listen time | Post / withdraw |
|---|---|---|---|---|---|
| IPC 0.0 | Q3 | Q3 | Q3 | 0 s | Skipped |
| QMUX 1.16 | Q3 | Q3 | Q3 | 0 s | Skipped |

The [control flow](probe/src/probe.c) returns immediately on explicit rejection. The event counters at 0/0 and Bad 0 therefore provide no evidence about registration or event generation. Off and Post show dashes because neither operation ran. Exit 1 indicates partial success, with Release 0 after client cleanup. A [regression test](probe/tests/test_events.py) reconstructs all twelve lines from synthetic results, checking the exact six IMSA requests, zero waits and all three releases. No phone log or screenshot is stored here.

Q3 is a QMI internal error. A [server-side control](probe/tests/test_server.py) runs the 1520 Windows QCSI receive path at RVA 0x2ED0 against the 1520 IMSA service table. The requests are the same two empty reads and the exact subscription payload from 0.6. All three reached a synthetic application callback. When it returned failure, the real dispatcher emitted Q3 on all three. When it accepted the request the dispatcher emitted no automatic error. This test stops before an application could supply a successful reply.

With the 925 IMS settings table, the same 1520 server returned Q3 for a rejected VoIP GET callback. Requests 1E and 37 were absent from the table, never reached the callback and produced **65493 (0xFFD5)**. That differs from **213 (0x00D5)** observed on the phone. The server experiment demonstrates one way to obtain Q3 after successful dispatch. It neither identifies the 925 modem implementation nor explains Q213. No SIP transaction or carrier rejection was observed.

### Reading service versions and IPC nodes

The [0.7 reader](probe/src/catalog.c) uses two local lookups from the 925 client. It sends no QMI requests to IMS. All RVAs below refer to the [pinned RM-892 binaries](replay/inputs.json). The QMUX and IPC driver hashes each match across the ten surveyed S4 images. The installed firmware revision is still unknown.

* QMUX. The stock client at 0x5B54 requests a four-byte record and tests only its first 16 bits for a nonzero value. At 0x6A96 it fills the result with the requested major and transport instance. In the driver, control response 21 reaches the [service version list](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.24.8/data/qmi-service-ctl.json) decoder at 0x291C. The loop at 0x6602 copies major and minor into an eight-byte slot per service. The lookup handler at 0x18B7C gets the version pair from that slot. Six links can therefore return the same cached entry. They do not establish six independent servers or prove that any particular command works.
* IPC. The client at 0x5054 requests an ID, major, mask 0xFF and capacity. The driver at 0x9E24 calls 0x25C4 to search by the full service number and masked version, returning the service, version/instance, processor and port. Probe 0.7 retains only the count and first processor. In the Singapore 925 SYSTEM hive, `ControlSet001\Services\QCIPC_ROUTER\Parameters\ProcessorID` is 1. This is the local node reference for that factory image. A different node is not sufficient to identify its firmware or show whether IPC and QMUX share a backend.

[The emulator](probe/tests/test_directory.py) supplies a synthetic version list and IPC directory, executes the original driver code for all 21 lookups from the ARM app, and compares its log and screen with an independent model. A second test varies the link from 0 through 5 without changing the returned version. A third checks a major-version mismatch and two matching instances. Windows handle access, kernel framework functions and memory allocation are modeled.

### Testing the Mi 4 service names

The [Mi 4 kit](https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e/System32) includes two programs which act as QMI **servers** on Windows. These are distinct from the IMS and IMSA services the probe previously queried as a client.

| Mi 4 component | Argument setup / register call RVA | IPC service | Major | Result in the 925 VM |
|---|---|---|---|---|
| qcImsDataDaemon8974.dll | 0x5A16 / 0x5A44 | 0x302 (770), IMS data connection management | 1 | Local entry found |
| qcimsRTPSvc8974.dll | 0x27808 / 0x27836 | 0x28 (40), IMS RTP media | 1 | Local entry found |

The [test](probe/tests/test_server.py) runs each original call site to its imported registration function, checks the descriptor against the independent table scan and translates the arguments into the separate 1520 QCSI VM. That library runs its original registration routine with synthetic OS handles and a single IPC transport. The test captures its two event requests and eight-byte name record. Only the name record goes into the emulated 925 IPC registration handler. The test stops after local insertion, before notifications, then checks the result through the same lookup used by 0.7. It never contacts the real modem. The phone build contains none of this server code.

This establishes compatibility at **local name registration** only. The test does not load the donor services on WP8.1, execute a real data activation, process media, or show that the modem requests either service. DCM exceeds the one-byte QMUX namespace. Looking up its low byte there would query DMS by mistake.

### Probe 0.7 on the RM-892

**The handset advertises both IMS interfaces at 1.0. Their previous Q3 replies still leave IMS registration unknown.** [Probe 0.7](https://github.com/marsCatXdu/lumia_stuff/tree/78e439879285b89f53e1be4584acdb4b919a7fcf/volte/probe) returned Exit 0. The [screen regression](probe/tests/test_directory.py) supplies synthetic ports and reconstructs all twelve lines through both stock drivers.

| Service | Cached QMUX version | IPC match |
|---|---|---|
| IMS settings | 1.0 | Node 0 |
| IMSA status | 1.0 | Node 0 |
| RTP | 0.0 | None for v1 |
| DCM | Skipped | None for v1 |
| DSD and PDC | 0.0 each | None for v1 |
| VOICE | 2.1 | None for v2 |
| NAS, WMS, WDS, DMS | 1.25, 1.10, 1.23, 1.13 | None for v1 |

N0 identifies the first returned IPC processor. If this firmware uses the factory Windows ID of 1, both entries are remote from Windows. The node number cannot identify the implementation. A 0.0 pair supplies no positive QMUX version evidence. The missing IPC matches are scoped to the requested major and instant. VOICE and NAS illustrate why a negative IPC lookup alone cannot exclude a working service on another transport.

For comparison, the [1520 GB host tables](results/services.csv) declare IMS 1.23 and IMSA 1.10. The Mi 4 daemon has IMS 1.30, DSD 1.5, NAS 1.106 and VOICE 2.39. These are host definitions. The phone's cached versions are service protocol numbers, separate from the IDL library versions 4 and 6 and the transport.instance pairs used through 0.6. No minimum version for working VoLTE follows from those differences.

### What happens after the Mi 4 servers accept a request

The [callback tests](probe/tests/test_callbacks.py) pass synthetic 0x20 requests through the original 1520 QCSI decoder using the Mi 4 descriptors. A separate VM runs each donor's connection and request callbacks with the decoded body. The tests intercept the outgoing response and indication calls, then re-encode their bodies with QCSI. Each server returns an immediate response with result and error both zero before its modeled backend reports an outcome.

| Test | Donor operations observed | Later indication in the failure case |
|---|---|---|
| [DCM PDP activation](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_dcm_v01.h#L218-L339) | For APN `ims`, IMS type, LTE and synthetic profile 6, the donor requests `IMS-ims-v4` or `IMS-ims-v6`. Each forced failure produced four total calls to the activation stub for that family. | PDP ID 1, result 0, error 13, no address |
| [RTP initialization](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_rtp_v01.h#L907-L972) | The donor calls its registration routine after replying. Returning 1 from the stub produces an indication. Returning 0 gives no indication before this callback returns. | Status 1, no application ID |

The linked headers provide field names. The tested layouts come from the pinned binaries. DCM startup at 0x8BAE–0x8C26 sets the variable at 0x20B08 to 1. The handler at 0x31E0 checks that value after replying. Omitting that initialization in a separate run yields the same indication with **zero** attempts to reach Windows. The deactivation handler calls the variable `DatadCapability`. Keep the unusual result/error pair intact. This indication is distinct from the phone's Q3 and can occur without any carrier interaction.

RTP startup installs its dispatcher at 0x2788C. The connection callback installs a second function, which receives internal operation 0x94 from initialization. The test models the media registration call at 0x9ED8. No voice codec, audio path or RTP stream ran. Both experiments omit full service startup and substitute local stubs for OS, logging, allocation and transport operations. Neither demonstrates that the S4 modem actually calls these servers.

### Testing the Windows prerequisites

The RM-892 `CmOemUtil.dll` export at 0x124C creates a session and supplies the 20-byte criteria record `{4,1,3,2,1}`. It passes the supplied name to `CmGetFirstCandidateConnection` at 0x12C8. With a synthetic successful candidate the VM stops at the separate `CmAcquireConnection` call at 0x12D2. With a simulated failure and null output the original code closes the session and deinitializes. The [test](probe/tests/test_callbacks.py) also checks the six required exports against the pinned 925 `CmNet.dll`. Selection results and access policy are simulated.

[Probe 0.8](https://github.com/marsCatXdu/lumia_stuff/tree/843b5eb94db4489a8ae7d306aeb2f066796791c9/volte/probe) uses only the selection part. It makes one fresh session per fixed string, closes each without acquiring a connection and keeps only status and presence. The two IMS names assume the literal test APN. `Internet` is a comparison name with no guaranteed match. `IMS-probe.invalid-v4` checks whether a made-up name also returns a handle. A candidate could be a fallback. No result identifies a configured APN or establishes network reachability.

The [IPC test](probe/tests/test_host.py) runs the app's zero-mask directory requests and both unadvertised notification requests through the real 925 driver in emulation. Version 2 and 3 test entries exercise the broader lookup. At 0x9F6E and 0x9F18 the driver forwards the waits to its event and data queues. Queueing and cancellation in Windows are modeled. No service name is registered on the phone.

### Probe 0.8 on the RM-892

**Windows returned a candidate even for the invented name.** This makes handle presence alone inconclusive. The [screen regression](probe/tests/test_host.py) reproduces these results with synthetic values.

| Check | Handset result | What it establishes |
|---|---|---|
| Any IPC version | IMSA v1 on node 0, no DCM or RTP match | Neither host service was visible at lookup time. The search was no longer restricted to v1. |
| IPC open | OK | The app obtained a handle suitable for asynchronous I/O. |
| Event and data waits | Both cancelled | Windows accepted both waits and confirmed cancellation. No event or packet was read. |
| Connection Manager | OK, exit 0 | All four candidate lookups completed. |
| Internet, dummy, IMS v4, IMS v6 | All returned handles | The API can return a candidate for a made-up selector. The test did not inspect candidate identity. |

The observation does not establish that an IMS bearer exists or rule one out. The absence of visible DCM and RTP entries is consistent with missing Windows services. It does not tell us whether this modem expects them, whether another component performs those roles, or what caused the earlier Q3 replies.

### Testing a host request and reply in the VM

The [transport test](probe/tests/test_server.py) starts the 1520 Windows QCSI library with an existing synthetic peer and a completed data notification. The guest code at 0x3E20 obtains the length, reads an eight-byte processor/port pair plus the frame from a stub, then calls the dispatcher at 0x2ED0. The IDL table comes from the corresponding Mi 4 service. Requests use message 0x20 and transaction 7. Declining either request in a stub callback produces a Q3 response through the actual QCSI send path.

A [second run](probe/tests/test_callbacks.py) passes the decoded body to the Mi 4 callback in a separate VM. After dispatch it replays the callback's ordered response and indication through QCSI at 0x372C and 0x37E0. The Windows transport at 0x470C supplies the original peer address to the simulated write. The test checks every output frame, including transaction 7 for the reply and 0 for the indication.

| Synthetic request | First frame | Second frame |
|---|---|---|
| DCM, IPv4, APN `ims`, simulated activation failure | Success response | ID 1, result 0, error 13 |
| RTP initialization, simulated media return 1 | Success response | Status 1, no application ID |

This extends the previous codec and callback checks to the transport boundary. The two VMs exchange typed messages. They do not reproduce real callback timing, service discovery, modem behavior, an IP connection or audio. No service is advertised on the phone.

### How Windows identifies a connection

The RM-892 factory helper supplies a 1,000-byte version-4 buffer and requests detail level 1 at 0x12F4. It compares the 16-byte field at offset 0x318 against the cellular type GUID, then uses the UTF-16 name at offset 4. The [ARM tests](probe/tests/test_selection.py) exercise the helper on cellular, noncellular and failed responses and stop before reading a profile. They also execute the RM-892 `CmNet.dll` exports for both detail levels and for direct name lookup up to a simulated RPC call. A synthetic server returns a record or a nonzero result. The server's actual permissions, routing and record contents remain unknown.

[Probe 0.9](https://github.com/marsCatXdu/lumia_stuff/tree/874d2348f2711172c6fe4d0af333c3768a6d4ab7/volte/probe) compares exact name and type pairs for the first candidate and for a direct lookup of the same string as a connection name. A selector can match a policy without naming the selected connection. See Microsoft's [CMPolicy terminology](https://learn.microsoft.com/en-us/windows/client-management/mdm/cmpolicy-csp) for the distinction. The later Windows documentation is only a reference for terminology and type GUIDs. The layouts and entry points come from the WP8.1 binaries.

There is an important difference in timing. The factory helper acquires the connection and an NDIS reference before it reads details. The app skips both operations. A details error on the handset could reflect this difference. The app cannot prove activation or infer the APN from a name and type.

### What the VoLTE settings mean

The Singapore 925 image includes `CspIms.dll`. The [isolated test](probe/tests/test_provision.py) runs its operation handler at 0x2B2C with simulated cellular and registry calls. The handler passes a 528-byte structure with leading words 528, 1 and the requested switch value to a cellular interface. It then writes two values under the default CellUX key in the simulation.

| Operation | Switch argument | VoLTEStatus | ShowVoLTEToggle |
|---|---|---|---|
| Enable | 1 | 0 | 1 |
| Disable | 0 | 0 | 0 |

Returning either success or 0x80004005 from the simulated cellular interface gives the same writes for each operation. The handler propagates the failure. A visible switch cannot establish that the cellular operation succeeded, and status 0 cannot distinguish these two operations. Neither value is present under the default key in the examined Singapore factory SOFTWARE hive. The installed firmware revision and effective per-SIM settings are unknown. Probe 0.9 reads only these two default values and never invokes the operation handler.

### Probe 0.9 on the RM-892

**All five first selections returned the same cellular name and type.** The first and last Internet controls agreed. The [ARM regression](probe/tests/test_routes.py) reconstructs the eleven result lines with synthetic handles and names.

| Selector | First candidate | Direct lookup |
|---|---|---|
| Internet | C1 | D13003 |
| IMS-probe.invalid-v4 | C1 | D13003 |
| IMS-ims-v4 | C1 | D13003 |
| IMS-ims-v6 | C1 | D13003 |
| Internet again | C1 | Skipped by design |

Connection Manager initialized and the run returned 0. Both default CellUX values were absent, consistent with the Singapore factory hive. The phone's effective per-SIM policy remains unknown.

The [result-code test](probe/tests/test_mapping.py) joins the event value map in the pinned `CmNet.dll` to its message table. **13003 means `CMRE_INVALID_CONNECTION`**. It is distinct from `CMRE_NO_CONNECTIONS` and `CMRE_CONNECTION_DOES_NOT_EXIST`. Each of the four literal strings failed as a direct connection name. None provided a positive control for that API.

This supports a common first candidate, possibly a fallback, for this app and its requirements. The test neither enumerates later candidates nor impersonates a system service. It cannot rule out a separate carrier profile. In particular, the strings used by the Mi 4 service as policy inputs differ from the carrier-specific names below.

### Which modem profile corresponds to the IMS ID?

The [SG postpaid templates](results/singapore.csv) for the RM-937 Lumia 1520 give a stronger lead than a guessed name. In the pinned `ProvisionDataCriticalSettings.cab`, entries 6296 (Singtel), 6317 (M1) and 6338 (StarHub) each contain an enabled, non-always-on IPv4v6 connection with APN `ims`. The display labels differ but all three use the same `OemConnectionId` for that entry. These are comparison samples. They do not identify the test SIM or establish what a current operator requires.

| Entry in these templates | OEM connection ID | 1520 table index value | 925 3GPP profile request |
|---|---|---|---|
| Always-on data | `9476C91D-608F-47B6-856A-1D90C1BED333` | 1 | 1 |
| IMS | `6F614DA0-BEAF-493B-BFBF-445C782AAEA0` | 2 | 2 |
| Ut / XCAP | `A4D83D5C-0090-4E85-9999-4EC0BFF23117` | 3 | 3 |

The [offline test](probe/tests/test_mapping.py) verifies the cabinet entries and runs the Singapore 1520 broadband driver's table initializer at 0x1AF7C. Its three relevant records start at offsets 0x140, 0x460 and 0x488 from the table at 0x65848. It verifies the stored values only on this image. The values are profile selectors, independent of the positions of the rows in the table.

On the Singapore 925 image the test runs the read branch at 0x32E4 in `qcmbb8960.sys` with a synthetic adapter and one OEM ID at a time. It executes the original table initializer at 0x31098 and 28-entry search at 0x31768. The path at 0x3624 uses the record fields at +0x10 and +0x14. The routine at 0x25040 prepares message 0x2B. The VM models allocation and stops at 0x7448 before submission. The three rows yield profile type 0 (3GPP) and indices 1, 2 and 3 respectively. An all-zero GUID fails lookup before a request is created.

**The stock S4 driver knows how to map this IMS ID to profile 2.** That fact is independent of whether Windows has provisioned the ID, the modem has a usable profile there, or the modem has a working IMS stack. The SG 920 and 1020 drivers have the same hash as the SG 925 driver, but the handset experiment is limited to the RM-892. The device's installed firmware revision is still unverified.

### Testing the two modem slots

[Probe 0.10](https://github.com/marsCatXdu/lumia_stuff/tree/86a4551b25d5278cb4d63454a88441ffb4d83893/volte/probe) requests the 3GPP profile list and the settings for **only slots 1 and 2**. It uses one WDS client. No slot depends on the list query succeeding. The app does not read slot 3, try other indices or modify a profile.

| WDS request | Message | Request body in hex | Data retained from a successful read |
|---|---|---|---|
| Get Profile List, 3GPP | 0x2A | `10 01 00 00` | Presence of indices 1 and 2 |
| Get Profile Settings, data control | 0x2B | `01 02 00 00 01` | APN comparison, PDP type, disabled flag, P-CSCF via PCO or DHCP, IM CN flag |
| Get Profile Settings, IMS candidate | 0x2B | `01 02 00 00 02` | Same fields |

The [S4 encoder tests](probe/tests/test_idl.py) check these bytes against the driver's service definitions, including the list, a successful settings record and a profile error. The [app test](probe/tests/test_profiles.py) verifies the three frames through the factory 925 QCCI client using a synthetic transport. Field names follow the [WDS definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.c#L2145-L2390). Profile settings TLV 0x22 is the IM CN flag. The earlier runtime-settings request 0x2D has a different layout.

As a separate control, the app looks up the first cellular Internet candidate by its own returned name, then tries the dummy name. The expected discriminating result is `C1/C1` with `D13003` for the dummy. This would establish that a real entry can be found by name in the app's context. It would not identify C1 with modem slot 1. All three numbers in C1, P1 and P2 have meaning only within their own tests.

### Probe 0.10 on the RM-892

Both profiles are populated. The Windows positive control also worked. The results below are from the WP8.1 device screen. The [regression test](probe/tests/test_profiles.py) reproduces the display with invented input values. It cannot recover the underlying APNs, labels, or total number of profiles.

| Check | Observed | Interpretation |
|---|---|---|
| WDS 1.16 | List OK, P1/P2 1/1, both reads OK | Both indices are present and readable on this endpoint. The pair of ones records membership only. |
| P1 | APN=ims no, v4, disabled 0, PCO/DHCP/IM 0/0/0 | A nonempty APN other than the exact string `ims`, ignoring case. The disabled flag is clear. |
| P2 | APN=ims no, v4v6, disabled 0, PCO/DHCP/IM 0/0/0 | Also populated. The dual-stack setting agrees with the 1520 examples. The exact APN does not. |
| CM Net/own, Dummy | C1/C1, D13003 | The real candidate name resolved back to the same cellular key. The invented name failed. This supports the distinction between candidate selection and direct lookup in 0.9. |
| Release, Exit | 0, 0 | The client released and the checks completed. IMS registration remains unknown. |

This rules out the simple explanation that the mapped slot is missing. The two negative APN tests cannot tell whether the names match each other. A qualified name starting with `ims.` would also yield `no`. The three zero flags describe saved P-CSCF and IM CN options. They do not describe the active bearer. **Leave P2 intact.** Its role on the phone remains unresolved.

### Comparing stored settings, LTE attach and Windows

[Probe 0.11](https://github.com/marsCatXdu/lumia_stuff/tree/836ce1818dbb48f32acc967c23b43b822616299d/volte/probe) checks how much the two profiles overlap with the phone's data configuration. The [WDS batch](probe/src/roles.c) uses a single client and sends these five independent requests in order. The app never uses a returned index to fetch another profile.

| Read | Message | Request body in hex | Interpretation |
|---|---|---|---|
| P1, P2 | 0x2B twice | `01 02 00 00 01`, then `01 02 00 00 02` | Full APN comparison and saved PDP type |
| Default | 0x2C | `01 01 00 00` | 3GPP default settings. The value may differ from a numbered slot. |
| Attach | 0x85 | Empty | LTE attach APN, IP type and over-the-air attach flag. This is independent of the probe client's packet-data link. |
| Default slot | 0x49 | `01 02 00 00 00` | Configured default profile number for 3GPP, embedded family. Only this row directly returns an index. |

The [S4 layout checks](probe/tests/test_idl.py) use the pinned driver tables and Qualcomm encoder for structures with payloads. The attach request has zero declared bytes. The [raw-client test](probe/tests/test_roles.py) checks the actual five outgoing frames with the stock client and a simulated transport. For TLV 0x11, attach uses 0/1/2 for IPv4/IPv6/dual, while profile settings use 0/1/2/3 for IPv4/PPP/IPv6/dual. See the [default settings descriptors](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.c#L2586-L2639), [default family](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L7880-L7946) and [LTE attach fields](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L9950-L9974).

On Windows the probe repeats the positive control. It requests a configuration only after the first cellular candidate is found again by its returned name and type, and the session closes successfully. The [configuration tests](probe/tests/test_config.py) run the following code from the pinned Singapore RM-892 image in separate ARM emulators with synthetic input.

| Component and RVA | Observed behavior in the VM |
|---|---|
| CmCspWwan.dll 0x201D4 | Writes a version 2 cellular record of 0x2C0 bytes. The APN begins at +0x0C, with room for 64 UTF-16 units. The OEM ID begins at +0x2A4. Names with the same 63-unit prefix can collapse to the same returned value. |
| CmService.dll 0xCC00 | Copies the common record and reports the provider length at +0x154. Provider data starts at +0x158. Combined size is 0x418, APN offset +0x164 and OEM ID offset +0x3FC. |
| CmNet.dll 0x5D1C | Passes the name, caller buffer and length through the configuration getter. The modeled RPC boundary returns either the combined record or an error. |

Object lookup, dispatch and RPC are modeled. The VM cannot establish device permissions or the installed provider version. The [phone reader](probe/src/routes.c) accepts only the tested size and versions, rejects potentially shortened names for comparison and classifies the OEM ID against the three public template IDs. It discards the full record after the check. A failed getter leaves the WDS results intact.

### Probe 0.11 on the RM-892

**P1 is the embedded default. P2 has a different APN.** On this handset the P1 APN matches all three data comparisons. The first Windows Internet candidate also carries the expected OEM data ID. The [screen regression](probe/tests/test_roles.py) uses invented names with the same equality pattern.

| Evidence | Observed |
|---|---|
| WDS | 1.16, default slot P1, release 0, exit 0 |
| Saved P1 and P2 | P1 A1 IPv4, P2 A2 IPv4v6. Both hints were `other`. |
| Default settings and LTE attach | Both A1 IPv4, OTA 1 |
| Windows Internet candidate | C1, A1, ID data |

This is evidence against P2 being the embedded default or sharing the observed attach APN. The result does not exclude another service using P2. No active bearer mapping, SIP registration or IMS voice service was measured. The `other` category means the short hint list did not recognize the string. It does not identify the operator.

### Is P2 exclusive to IMS?

No. The [expanded test](probe/tests/test_mapping.py) reads all 28 distinct OEM IDs from the pinned RM-892 driver's initialized table at RVA 0x44BE8. It runs each ID through the same 3GPP read path with the same synthetic adapter state. Three IDs produce WDS Get Profile Settings for type 0, index 2.

| OEM ID | RM-937 Singapore image carrier database |
|---|---|
| `6F614DA0-BEAF-493B-BFBF-445C782AAEA0` | 55 entries with the voice template suffix `_v$(__MVID)@WAP` |
| `EB1826E8-5D5A-4BE5-BE34-943EC6679DEE` | No matching OEM ID found in the tested templates |
| `BD382A7A-8777-47C5-969C-39023DB382E8` | No matching OEM ID found in the tested templates |

The test covers 1,244 numbered UICC connection documents with a `CM_CellularEntries` section in that cabinet, across operators. Of the 55 entries, 44 use `ims`, six use `mcnims`, two use `ntnvolte-srn`, one uses `ims-olp` and two contain the literal `none`. The latter may be placeholders. These are historical provisioning examples. The counts give no estimate of present-day service support. A negative exact APN comparison cannot rule out a voice template. The alternative IDs' functions remain unknown.

### Checking the Windows cellular inventory

[Probe 0.12](https://github.com/marsCatXdu/lumia_stuff/tree/17ffd5e50be3f4a422bc5eac6e636d5a87ae6947/volte/probe) sends just two WDS Get Profile Settings requests, for P1 and P2. It compares their full APNs with the entries returned by Windows for four specific cellular provider types. The 0.11 candidate read saw one entry only. The [new implementation](probe/src/inventory.c) checks each configuration's provider type, layout and size, then counts APN matches and OEM IDs separately. A match on the same record is stronger evidence than two unrelated positive counts.

The following [offline checks](probe/tests/test_cellular.py) use original RM-892 Thumb code with synthetic lists. The process state, RPC, memory allocation and synchronization are modeled. The provider filter belongs to the configuration record. The cellular GUID used in 0.9–0.11 came from the separate connection details record.

| Module and RVA | Evidence |
|---|---|
| CfgSPCellular.dll 0x60A0, 0x264C | Four type IDs and a caller that passes the type by value. It initializes a version 4, 140-byte list and retries on 13010. With two matches the required size was 270 bytes. |
| CmNet.dll 0x5FB8 | The exported typed enumeration passes 16 bytes of type data and a caller-owned buffer with a size pointer. The test intercepts the RPC and supplies the response from the emulated service. |
| CmService.dll 0x14C10, 0xE730 | Checks the row flag at +0x224 and compares the type at +0x1CC. Returns version and count followed by names at +8 with 130-byte stride. On success the supplied size can remain unchanged. |
| CmService.dll 0xCC00 | The common record begins at object offset +0xC8. This places the provider type at +0x104 in the configuration returned to the app. The [combined test](probe/tests/test_inventory.py) feeds the serialized records to the ARM app with a simulated transport and the stock QCCI client. |

The Windows list and WDS reads are separate snapshots. The probe checks for the P1 data control, discards malformed results and reports partial access. It never requests an unfiltered directory, opens a user data session or alters a configuration.

### Probe 0.12 on the RM-892

All four typed cellular lists succeeded and both listed records were readable. Neither Windows APN was missing or unusable. The [screen regression](probe/tests/test_inventory.py) recreates the counts using synthetic records.

| Observation | Inference |
|---|---|
| P1 and P2 both OK, Diff 1. P2 APN and name both classified as other | The modem has two different APNs. The hint list cannot identify P2. |
| APN P1/P2 1/0, data ID P1/all 1/1 | The known data entry matched P1 again. Neither Windows APN matched P2. |
| IMS ID, alternative IDs and voice tag all 0/0 | No visible record had the reference IMS ID, either other P2 ID or the tested voice suffix. |
| MMS tag P2/all 0/1 | One name had the MMS suffix. Its APN differed from P2. |

The counts can overlap. They cannot identify a second record by elimination. This supports a missing IMS entry **within the four Windows lists**. A hidden configuration, a different naming convention or a modem-only profile could still exist. Preserve both slots. No measurement establishes that P2 is safe to repurpose.

### Can the factory radio driver handle the voice switch?

The [0.9 experiment](#what-the-volte-settings-mean) stopped at the cellular interface. The [new tests](probe/tests/test_dm.py) follow the same item through the stock cellular queue, proxy and command handlers in separate ARM VMs. They use executor 0, synthetic objects, an idle queue, simulated memory and OS calls, and no live radio. Addresses below are RVAs for the [pinned images](replay/inputs.json). The installed handset's firmware revision remains unknown.

| Stage | Result |
|---|---|
| RM-892 CellularAPI.dll | The interface at 0x1820 selects GET at +0x48 and SET at +0x4C. The handlers at 0x679FC and 0x6795C reach the proxy imports with item 25. Both Boolean values survive the write path in the VM. |
| RM-892 rilProxy.dll | GET 0x39A4 and SET 0x39C8 build commands 0x5C and 0x5D. After the 12-byte header, GET carries two words, executor and item. SET appends the 528-byte value. A separate test checks callback arguments with a simulated error. |
| RM-892 WMRil.dll | Parameter handlers 0x1D56C and 0x51D90 accept those 8- and 536-byte bodies. Execution at 0x1C768 and 0x51310 rejects item 25 before the QMI helper at 0x7178. The driver's own lookup at 0xE8C60 names error 0x81000005 as RIL_E_OPNOTSUPPORTED. |
| RM-937 WMRil.dll | The lookup at 0x1307F4 names item 25 as RILDMCONFIG_IMS_VOICE_ENABLED. GET 0x22BBC reaches the QMI helper at 0x9A7C with IMS message 0x37. SET 0x64730 reaches it with 0x36. The simulated off and on requests differ in the value byte. |

The 925 branches at 0x1C7D6 and 0x51396 bound the selector to 1 through 7. Positive controls matter here. On GET, items 1 (SIP T1), 4 (SMS format) and 7 (IMS test status) reached slot 8 with IMS messages 0x25, 0x27 and 0x26 respectively. Item 8 failed locally too. For the 1520, a separate test decodes two synthetic successful 0x37 replies with the stock Qualcomm decoder and supplies the decoded bodies to the GET handler. Windows returns a 528-byte Boolean value matching TLV 0x13 even when adjacent TLV 0x12 has the opposite value.

The [later SDK declarations](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapitypes.h) and [getter signature](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/rilapi/nf-rilapi-ril_getdmprofileconfiginfo) help interpret the fields. The execution results above come from WP8.1 binaries. Reaching a submission helper says nothing about modem acceptance. The Windows control path and the modem's support for IMS voice remain separate questions. An APN edit alone cannot extend this driver's command range.

### Checking the installed radio driver

[Probe 0.13](https://github.com/marsCatXdu/lumia_stuff/tree/51105dc12bb00f577d988f5c7c88d55ef2b365da/volte/probe) compares Windows readback with four direct, empty-body QMI requests in one run. The app has no RIL setter. It asks for equipment state, voice item 25, SIP item 1, SMS item 4 and IMS status. Then it uses the first usable endpoint for each service to read IMS 0x25, 0x27 and 0x37 and WMS 0x48. Those calls are independent snapshots. Neither route proves that the other uses the same endpoint.

### Probe 0.13 on the RM-892

The Windows radio proxy opened, equipment state succeeded, the proxy closed and both QMI clients released cleanly. The [regression test](probe/tests/test_radio.py) recreates the eleven displayed lines from synthetic replies. Exit 1 means partial results. Windows errors below came through the callback after submission.

| Windows read | Result | Independent direct read |
|---|---|---|
| IMS voice, item 25 | 0x81000005, operation unsupported | IMS 0x37 returned Q213 |
| SIP T1, item 1 | 0x81000001, phone failure | IMS 0x25 returned Q3 |
| SMS format, item 4 | 0x81000001, phone failure | IMS 0x27 returned Q3 |
| IMS status | 0x80004005, unspecified failure | WMS 0x48 returned Q52 |

The first three direct results used endpoint 0.0 and WMS used 1.16. Neither switch value nor the service mask was available. The phone confirms a working radio API and a specific rejection for item 25, consistent with the [factory driver](#can-the-factory-radio-driver-handle-the-voice-switch). Only the offline run observes the internal branch. We cannot identify the exact installed DLL, infer a modem write or conclude that Windows forwarded any particular request from this screenshot.

### Why did Windows return 0x80004005 for IMS status?

The [earlier experiment](probe/tests/test_ril.py) supplied a valid ISIM application handle to isolate the WMS response. For Q52 it predicted 0x81000047. The [new experiment](probe/tests/test_isim.py) executes the 925's actual lookup before supplying any messaging reply. It uses a synthetic UIM service with one card and configurable applications.

The RM-892 GetIMSStatus command at RVA 0x225BC calls 0x227F4 before the WMS helper at 0x22928. With the UIM service available, the first helper enters 0xDEEA4. The driver iterates the card and application vectors. At 0xDF0D4 it checks the application's type against 7 (ISIM). On a match it copies the handle at +0x0C. Exhausting the list reaches 0xDF17C and returns 0x80004005 before WMS is queried.

| Emulated case | First modem read from the status handler | Result |
|---|---|---|
| 925, USIM alone or other applications without ISIM | None | 0x80004005 |
| 925, USIM and ISIM in either order | WMS 0x48, Q52 | 0x81000047 |
| 925, ISIM and registered messaging reply | WMS 0x48 | Mask 1, SMS only |
| 1520, inject 0x80004005 at lookup helper 0xD7CA0 | IMSA 0x21, Q3 | 0x81000001 |
| 1520, same lookup failure with synthetic full cellular voice | IMSA 0x21, then IMS settings 0x28 | Mask 2, no valid application handle |

The 1520 takes the failure branch at 0x2AEAC and still queries IMSA. It uses simulated settings replies. Neither experiment authenticates to a network. **A missing ISIM is one reproducible explanation of the Windows error.** The error is generic. The [0.14 result](#probe-014-on-the-rm-892) below checks the application types. The earlier Q3 and Q213 replies are independent problems. [GSMA IR.92](https://www.gsma.com/newsroom/wp-content/uploads/IR.92-v9.0-1.pdf#page=12) specifies a USIM path when no ISIM is present. This does not establish that this firmware implements it or that a particular carrier will accept the phone.

### Probe 0.14 design

[Probe 0.14](https://github.com/marsCatXdu/lumia_stuff/tree/807d93a9e001cadccedc2c6d627ba58645133e5a/volte/probe) compares the application types exposed by Windows and the modem for slot zero. It also reads Windows IMS status and the two candidate service paths. All requests use existing read interfaces. No card file is opened and no authentication, call or registration is requested.

| Source | Validation |
|---|---|
| Windows | The 925 proxy export at 0x4CA8 builds command 0x0D. GetCardInfo at 0x18C48 builds a 28-byte header and up to nine 324-byte records via 0xBF624. The type field at +12 is read only when valid. USIM is 5, ISIM is 7. The tests pass the emulated driver's records through the compiled app. |
| Modem | UIM service 0x0B GET 0x2F takes an empty body. The 925's IDL describes a 1,308-byte decoded reply. The app checks the [legacy card status](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-uim.json) at 0x10 and checks slot validity at 0x12 when present. Type [2 is USIM and 5 is ISIM](https://distributions.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.UimCardApplicationType.html). State 7 indicates readiness. |
| Status | WMS 0x48 gives the messaging control. IMSA 0x20 and 0x21 query registration and service status directly, independent of the Windows ISIM check. A failed or missing field is unknown. |

### Probe 0.14 on the RM-892

The handset reported a ready USIM, no ISIM on either path, Windows IMS status 0x80004005 and no service mask. Windows counted two applications and UIM counted one. The question mark in the second readiness position is expected when there is no ISIM record. WMS 0x48 still returned Q52 on 1.16. Both direct IMSA reads returned Q3 on 0.0. Those reads do not depend on the Windows ISIM lookup. No registration or voice status is available. This result gives no evidence of a carrier rejection.

The [application list test](probe/tests/test_app_list.py) explains the count difference. It decodes a synthetic UIM reply using the 925 SG client and driver tables. It then runs the factory `AddAppsToCard` routine at RVA 0xD8BE8 with the first slot. The test supplies references, memory, handles and successful per-app setup. It records the type at +0x14 at the insertion helper and models the growing list length. It stops after the loop.

| Modem types | Windows types at insertion |
|---|---|
| None | MF |
| USIM | MF, USIM |
| USIM, ISIM | MF, USIM, ISIM |

In the single-USIM case, the driver calls 0x9C160 at 0xD8DE2 before processing the modem entries. It creates a record of type 2 for the card's master file (MF). The loop then supplies type 5 for USIM. The test checks the names for types 2, 5 and 7 against the driver itself at 0xEB7D0. It passes the captured types through the card serializer and status lookup with the synthetic replies above. The compiled 0.14 app reproduces all eleven lines. The original screenshot did not expose MF explicitly, so 0.15 now reports it.

**The local lookup failure fits the phone.** Bypassing this one check would still leave the separate Q52 and Q3 results. There is no basis here for a SIM swap or another APN edit. Keep P1 and P2 unchanged.

### How do the drivers classify the same IP call?

The [call test](probe/tests/test_call_type.py) exercises both factory QCCI decoders with their own radio library tables. It uses synthetic VOICE v2 all-call-status indications (0x2E, TLV 0x01) and get-all-call-info responses (0x2F, TLV 0x10). Each input contains one seven-byte record after its count. Both decoders preserve the fields and expand the entry to 28 bytes. The test passes the decoded entry to the stock call object constructor and `UpdateCallInfo` in each image.

| Synthetic conversation | Raw type / mode in both objects | 925 SG Windows type | 1520 GB Windows type |
|---|---|---|---|
| Ordinary voice on GSM | 0 / 2 | 1, voice | 1, voice |
| Ordinary voice with LTE mode as a control | 0 / 4 | 1, voice | 1, voice |
| IP voice on LTE | 2 / 4 | 1, voice | 8, IMS |
| IP voice on WLAN | 2 / 7 | 1, voice | 8, IMS |

The 925 constructor (0xE5650) initializes the Windows record at object +0x14 with type 1 at +0x2C. Update at 0x9692C saves mode at +0xCD0 and type at +0xCF8, leaving the Windows type at 1 in these runs. The 1520 constructor (0x12367C) initializes the Windows record at +0x18. Update at 0xC3F20 calls 0x124FB4 and sets the type at +0x30 to 8 for IP voice. Both records carry the type-valid bit. See the [VOICE definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.h), [wire layout](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.c) and [Windows call types](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/rilapitypes/ne-rilapitypes-rilcalltype).

These are local object updates with simulated allocation and synchronization. The VM does not demonstrate that the modem can produce such a record, that earlier indication handling accepts it, that a final Windows notification survives, or that audio works. In particular, type 8 alone cannot distinguish LTE from WLAN.

### Windows driver version selection

The [interface test](probe/tests/test_interface.py) runs `GetDriverVersionClass::Execute` with a synthetic driver object and initialized version bounds. With a requested range of 3–23, the 925 SG routine at 0x1D724 selects 11 and the 1520 GB routine at 0x247F8 selects 23. With a range of 21–23 the 925 takes the error branch and the 1520 selects 23. With exactly 21 the 1520 also takes the error branch. The [later SDK](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapitypes.h) calls level 21 `WPB_VOLTE_DRIVER_VERSION`. This is a compatibility clue. It does not prove a particular OS component enforces that level or that changing the number would implement its interface.

Both commands store the selection into the driver object at +8. The handset probe avoids that negotiation. The separate `RIL_Version` export is a different interface.

### Probe 0.15 design

[Probe 0.15](https://github.com/marsCatXdu/lumia_stuff/tree/97946e9da547ed5dd3b0b2cb55a90f613bb1f705/volte/probe) compares the three system files with the exact 925 SG replay inputs and checks the Windows MF flag. It also implements an independent [call reader](probe/src/calls.c). The mobile app requests only the current VOICE list. It counts a connected IP voice call on LTE only for an individual record with state 3, type 2 and mode 4. A valid empty list, an omitted list and a failed request are different outcomes. Run idle. There is no reason to place a test call for this step.

### Probe 0.15 on the RM-892

**The phone matched all three 925 SG files.** The Windows radio driver, Qualcomm client and Windows radio proxy on disk each had the same SHA-256 as the [pinned inputs](replay/inputs.json). The [ARM regression](probe/tests/test_calls.py) now reproduces the entire dialog with those files and a synthetic idle reply. This ties the user-mode experiments to the installed files. It does not establish the running modem version or prove a particular branch executed on the handset.

| Read | Handset result | Consequence |
|---|---|---|
| Windows card | Two entries. MF 1, USIM 1, ISIM 0 | Confirms the extra record predicted by the 0.14 experiment. |
| VOICE 0x2F | Endpoint 1.16, success, zero calls and zero conversations | The call list was explicitly empty. The direct reader works at idle. |
| Cleanup | Close OK, release 0, exit 0 | Diagnostic completed. |

IP, LTE and IP+LTE here count **call records**. LTE 0 on an idle phone says nothing about its data connection. The experiment has not observed an actual IP call, IMS registration or audio.

### Outgoing voice from Windows to QMI

The [outgoing test](probe/tests/test_outgoing.py) builds synthetic dial parameters entirely inside ARM VMs. The 925 proxy has both entry points. The test stops after the proxy writes its 12-byte command header and runs the parameter bodies through each factory driver's initializer. No request reaches a device. There is no callable modem transport in this test.

| Windows proxy entry | Body bytes | 925 SG InitParams | 1520 GB InitParams |
|---|---:|---|---|
| RIL_Dial_V1 at 0x4484 | 536 | Accepted | 0x80070057 |
| RIL_Dial at 0x44D4, explicit IMS type 8 | 1,228 | 0x80070057 | Accepted |

The 925 routine at 0xFDB4 requires 0x218 bytes. Its check precedes inspection of an extended call type. The 1520 routine at 0x12C5C requires 0x4CC bytes. The V1 body contains the executor, address and options. The V2 body adds a call type, media-offer flag and media data. Compare the [proxy signatures](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapi.h) and [structures](https://github.com/tpn/winsdk-10/blob/9b69fd26ac0c7d0b83d378dba01080e93349c2ed/Include/10.0.16299.0/um/rilapitypes.h). The test feeds the bodies directly to the two handlers. A Windows service could select or transform a request earlier. The result does not show what the system dialer sends.

The second stage validates the accepted body and executes the 925's request builder up to its submission helper. On the 1520 it runs the separate FillInDialRequest routine. The inputs have no media offer or caller-ID options. The VM models service references, ordinary call classification, conversion of one artificial character and memory operations. Each phone's own QCCI encoder serializes the resulting VOICE 0x20 structure.

| Input | Call type 0x10 | Service 0x16 | Audio 0x18 |
|---|---|---|---|
| 925 V1 | 0, voice | Omitted | Omitted |
| 1520 V2 unknown type 0 | 0, voice | 1, automatic | 3, TX and RX |
| 1520 V2 voice type 1 | 0, voice | 9, circuit switched only | Omitted |
| 1520 V2 IMS type 8 | 0, voice | 6, LTE | 3, TX and RX |

**The differentiating field in this example is service selection.** The 1520 uses type 0 even on the IMS path. Type 2 in a call status record is a different observation. See the [service choices and audio flags](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.h) and [field definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.c). Omission of the selector by the 925 leaves the modem's default behavior unknown.

The 925 and 1520 typed structures occupy 376 and 2,136 bytes respectively. The 925 decoder and encoder preserved all three synthetic 1520 wire requests byte for byte. A second check adapts the one fixed legacy fixture by supplying just LTE service and the two audio directions. The matched 925 encoder then reproduces the 1520 IMS bytes exactly. This proves host serialization for this case. It does not show that the 925 modem implements those values, that a bearer exists or that the network accepts a call. The adapter stays in the offline tests.

### Probe 0.16 on the RM-892

[Probe 0.16](https://github.com/marsCatXdu/lumia_stuff/tree/9391d850e66ea1738f6bb814a716bd201ab5e60b/volte/probe) asks about optional fields using VOICE **0x1F**. The only other requests are DMS 0x23 for the revision and VOICE 0x41 for the existing TTY control. The compiled app has no RIL or dial interface. [Transport tests](probe/tests/test_fields.py) check every outgoing message and body with both a mock and the 925 QCCI client. The 1520 VOICE table supplies an independent encoding check for 0x1F, which is absent from the 925 VOICE table. The probe uses the raw read interface. The [common metadata definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/common_v01.h) and [layout](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/common_v01.c) describe the bit order and length.

| Subject of 0x1F | Mask | Comparison |
|---|---|---|
| 0x41 configuration | Request | TTY 0x13 previously worked. Domain selector 0x18 previously gave Q1. |
| 0x2F call list | Response | Probe 0.15's idle read returned list field 0x10. |
| 0x20 outgoing voice | Request | Type 0x10, service 0x16, audio 0x18 and video 0x19. The app never submits 0x20. |

**The RM-892 matched the SG modem image on disk. All three field queries returned Q71.** The [screen regression](probe/tests/test_fields.py) uses a modeled matching checksum, a synthetic revision string and the observed modem results. Both QMI releases succeeded. Exit 1 records incomplete answers.

| Observation on WP8.1 8.10.12393.890 | Inference |
|---|---|
| `925 SG modem same` | The SHA-256 of the installed `qcdsp28960.mbn` matched the 32,980,044-byte [survey file](results/sha256.csv). The 0.15 Windows driver comparisons and this disk comparison make the SG image a useful reference. |
| `DMS 1.16 23 OK` and `Rev 14.15.000 0` | The nonempty DMS revision lacked a standalone match for the reference text at file offset 0xFF0. The comparison requires boundaries outside digits and periods. Neither the full string nor the executing image was captured. |
| `TTY OK 1` and `Fields 41 Q71` | A working field and a failed metadata query coexist in the same run. |
| `Fields 2F Q71` and `Fields 20 Q71` | 0.15 already returned a valid idle list. Q71 means [invalid QMI command](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html) for 0x1F. Support for the dial fields remains unknown. |

Retire the capability queries on this build. The offline serializer can represent the 1520 LTE selector. We still lack a working source of IMS registration state or evidence of a request for IMS connectivity.

### Does the modem ask Windows for an IMS connection?

The [0.8 directory result](#probe-08-on-the-rm-892) showed IMSA v1 on node 0 and no visible DCM or RTP provider. The [Mi 4 data daemon](#testing-the-mi-4-service-names) registers DCM as a Windows service. A similar division of work appears in [Open IMS Daemon](https://www.openimsd.de/pages/architecture.html). The 925 may have a different architecture. The narrow question is whether a new DCM advertisement alone elicits a request during an idle LTE session.

**[Probe 0.17](https://github.com/marsCatXdu/lumia_stuff/tree/3cef62bd62b60a26e11b4610eb940fa7b881acb7/volte/probe) is an opt-in active experiment.** It changes the IPC directory temporarily. A peer that selects this service gets no QMI reply and could time out or retry. It cannot establish a data bearer. The UI defaults to Cancel. Only Start launches the worker. There is no standalone 0.17 entry point.

The [worker](probe/src/watch.c) requires one IMSA v1 endpoint on node 0. It checks for DCM at any version before opening its own port and again after arming the data wait. With both checks clear, it advertises service 770, version 1, on that port. A separate lookup must find one v1 endpoint on node 1, the SG factory host ID. The app gives the first packet an eight-second window from the start of publication. It requests withdrawal even if the add reported an error, closes the port and checks the directory again. Directory checks and publication are separate calls. Concurrent registration, driver stalls or app suspension can affect timing and cleanup.

The [ARM test](probe/tests/test_watch.py) runs the app with modeled Windows calls and the original RM-892 IPC handlers in a separate VM. The table uses RVAs in the pinned `qcipcrouter8960.sys`.

| Step | Code exercised | Result with synthetic inputs |
|---|---|---|
| Publish | 0x9EDC → 0x24AC → 0x4010 | Name (770, 1) inserted on node 1. Local event 1 and router control 4 reached their delivery hooks. |
| Receive | 0x1118 through 0x11EC, then 0x99D4 through 0x9ABE | A queued 17-byte frame completed the wait with 25 bytes. The read returned two source words followed by the frame. |
| Withdraw | 0x9EDC → 0x253C → 0x4140 | A different port could not remove the entry. On the owning port the entry disappeared, with local event 2 and router control 5. |

The VM stops at both notification boundaries and simulates kernel queues, handle access, completions and time. It cannot establish delivery to the modem. The UI and packet tests also cover an existing service, failed publication, cancellation, a packet arriving too late, malformed lengths and incomplete cleanup.

A node-zero request with decimal message **32** would match the [DCM PDP activation header](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_dcm_v01.h). This is a different service from VOICE. The probe does not interpret the payload, so it cannot identify the requested APN or show successful activation. Such a header would justify testing a host DCM implementation offline against synthetic requests. An idle window leaves startup-only discovery, missing modem prerequisites and other architectures open. Neither result warrants a live dial attempt.

### Probe 0.17 on the RM-892

**The phone accepted the DCM name and removed it. No packet was observed during the eight-second wait.** [Probe 0.17](https://github.com/marsCatXdu/lumia_stuff/tree/3cef62bd62b60a26e11b4610eb940fa7b881acb7/volte/probe) showed one IMSA entry on node 0, DCM counts **0 → 1 → 0**, the temporary entry on node 1, and successful publication, withdrawal and port close. It ended with error 0 and exit 0. `Wait idle` skipped the packet read. All four question marks for sender, request, message and PDP are missing observations. The [screen test](probe/tests/test_watch.py) reproduces the result with a simulated idle port.

This run establishes the application’s ability to publish locally. The handset did not measure delivery of the advertisement. A service that only looks for DCM at startup, waits for another service, or requires modem configuration could give the same idle result.

### What the publication result measures

The [router test](probe/tests/test_comparison.py) continues past the delivery hook used by 0.17. It runs the pinned SG 925 driver through link selection, header construction and the transport callback with one synthetic link. Only the callback and OS dependencies are modeled at this boundary. No packet leaves the VM.

* The add routine calls the dispatcher at RVA 0x1CFC from 0x250C. The dispatcher obtains the link list at 0x49D0. At 0x1D6A–0x1D76 the link mask must overlap the requested mask, and the link field at +0x18 must be within the supplied limit. A zero limit argument selects 3.
* For these controls, the routine at 0x1BF8 also tests the byte at link offset +0x20. When the checks pass, it builds a 32-byte header and a 20-byte control record and calls the link function at 0x1CCC. The caller at 0x1D7E discards the per-link return value and exits with zero.

| Simulated transport | Calls reaching the link callback for two adds and two removals | Local directory and completion codes |
|---|---:|---|
| Matching link, callback succeeds | 4 | Both entries appear and disappear successfully |
| Byte at +0x20 clear | 0 | Same |
| Mask zero | 0 | Same |
| Field at +0x18 set to 4 with limit 3 | 0 | Same |
| Matching link, callback returns failure | 4 | Same |

The tests show that local success cannot distinguish those cases. They do not identify which case, if any, occurred on the physical phone. A reply from IMSA is evidence for a separate unicast exchange. It cannot acknowledge either name broadcast.

### Probe 0.18 comparison

[Probe 0.18](https://github.com/marsCatXdu/lumia_stuff/tree/75a5006470e3147c0811f7cd8e3f33567d6c0deb/volte/probe) tests whether the registration and service status replies change when the host advertises DCM alone or DCM and RTP together. The two names match the [Mi 4 server registrations](#testing-the-mi-4-service-names). These are name advertisements only. There is no functional host data or media service, and a requester can experience a timeout or retry. The app requires explicit consent.

[The client](probe/src/status_pair.c) requires the same IMSA v1 instance 0 on IPC node 0 seen in the earlier probes. In an ARM VM the original 925 QCCI code at 0x52D6–0x5316 copies a synthetic directory record into the 20-byte endpoint structure. The app passes the returned endpoint through unchanged. One open client makes up to four pairs of empty-body **IMSA** registration 0x20 and service status 0x21 GETs, each with a one-second timeout. These are unrelated to the identically numbered VOICE and DCM messages. There are no subscriptions, settings writes or QMUX fallback.

| Phase | Conditions for taking the two readings |
|---|---|
| Pre | Neither name is present. Continue only for the previously observed Q3/Q3 pair. |
| DCM | DCM alone is visible on node 1. Wait one second and check again. A different response pair ends publication here. |
| Both | Only after another Q3/Q3 pair, add RTP on its own port, wait 1.5 seconds and verify both v1 entries on node 1. With Q3/Q3, observe the remaining time in the shared eight-second window. |
| Post | Remove the names in reverse order. After successful cleanup and two empty directory lookups, wait half a second and read the same client again. |

The [worker](probe/src/watch.c) prepares both data waits before advertising. It checks for incoming traffic between reads. The first signaled port ends the experiment early. At most one packet is read, and only a framed node-zero request can supply a message number. A status read already in progress can delay observation. The code never sends a host response.

The [comparison tests](probe/tests/test_comparison.py) use synthetic status replies, real ARM client code and the original IPC driver with simulated Windows calls. They check the exact message sequence, early stops, other owners, unsuccessful cleanup, malformed frames and late events. The synthetic link and QCCI transport are independent.

### Probe 0.18 on the RM-892

**Both status reads returned Q3 in every phase.** On the WP8.1 RM-892, IMSA was on node 0. DCM and RTP were absent initially. The same open client produced the following results, also reproduced by the [screen regression](probe/tests/test_comparison.py) with simulated responses.

| IMSA request | Pre | DCM | Both | Post |
|---|---|---|---|---|
| Registration status 0x20 | Q3 | Q3 | Q3 | Q3 |
| Service status 0x21 | Q3 | Q3 | Q3 | Q3 |

The app observed no incoming packet. Both adds, removals and closes succeeded, both final counts were zero, and the two error codes, release and exit were zero. This is a completed negative result for **brief local advertisements on an already running phone**. The [router experiment](#what-the-publication-result-measures) leaves delivery to the modem unknown. No functional DCM or RTP service ran. These replies give no registration value or carrier rejection cause. Further idle name advertisements have little diagnostic value.

### What the 1520 initializers actually check

The [initializer tests](probe/tests/test_initialization.py) execute the pinned Singapore 925 and UK 1520 WP8.1 WMRil routines. The 925 routine at RVA 0xA4FF0 returned 1 on a successful client open and 0 on failure. In the tested path it issued no notification requests. The two 1520 initializers install handlers, then call the synchronous send wrapper at 0x1005D8. The VM executes the wrapper, providing a synthetic client, timeout, transport return and decoded response at the QCCI call boundary. The 1520 factory codec encodes the captured requests and decodes the supplied QMI replies.

| Simulated input | Settings 0xD7460 | Application 0xD6300 |
|---|---:|---:|
| Failed client open | 0 | 0 |
| Open succeeded, send returned −3 | 0 | 0 |
| Send returned 0, decoded QMI failure with error 3 | 1 | 1 |
| Send returned 0, decoded QMI success | 1 | 1 |

On the normal client path, 0x100838 branches to 0x100914 on transport success. Both initializers can return success with an eight-byte decoded result containing 1 and 3. This experiment controls the return at 0x13729C. It cannot tell us which response a physical 1520 receives. It shows why the initializer's return value alone cannot establish that a modem accepted a subscription.

| Client | Message | Captured request body, hex | Handler IDs, hex |
|---|---|---|---|
| IMS settings 0x12 | 0x2A | `13 01 00 01` | 2E |
| IMS application 0x21 | 0x22 | `11 01 00 01 12 01 00 01` | 24, 25 |

The 925 settings decoder accepted the 1520's 0x2A request with the 925 table. The [0.6 experiment](#probe-06-event-experiment) used 0x10 and 0x11 for IMSA, with no settings subscription. Here we preserve the two 1520 payloads. The 925 modem's support for these fields remains unverified.

For an independent read, the [0x26 registration manager response](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L1395-L1416) includes an optional IMS test-mode byte. With synthetic success and TLV 0x13, the 925 decoder sets the validity and value bytes at offsets 277 and 278. The [stock Windows item 7 GET](probe/tests/test_dm.py) preserved both Boolean values in a 528-byte result. Omitting the field yielded 0x81000001. Missing data must remain unknown. This flag and the newer VoLTE switch on item 25 are different settings.

### Factory defaults across twelve releases

[The NVI survey](provisioning.py) reads the [28 templates](results/provisioning.csv) listed in the firmware inventory, verifies each hash and summarizes the instructions without executing them. Two RM-937 images each include an additional pair with the suffix `_0`. Counts refer to templates, including duplicates between releases.

| Instruction for `/nv/item_files/modem/mmode/voice_domain_pref` | Full | Update |
|---|---:|---:|
| Write a single zero byte | 14 | 5 |
| Path absent | 0 | 9 |

The five updates with an explicit zero are the 925 Taiwan template and four 1520 templates. The Singapore 925 update omits the path. Nothing in this comparison tells us which instructions actually ran on a particular phone or what its current value is. This byte gives no simple explanation for the difference between driver generations.

None of the 1,390 named file writes matched the case-insensitive expression `ims(?!i)|volte|qipcall`. The search excludes IMSI and the 34 deletion records, including deletions with a data field. There are 6,948 numeric writes whose meaning is outside this check. The name search cannot rule out IMS configuration in numeric items, opaque structures, later provisioning or modem defaults. No device NV access was used.

### Probe 0.19 design

[Probe 0.19](https://github.com/marsCatXdu/lumia_stuff/tree/f20809211f03d4d3b107267dbabd768166263b31/volte/probe/) checks whether either exact notification request succeeds on the 925 and whether the three GET results change on those same clients. It runs after boot and does not reproduce startup timing. The order is an experimental choice. It uses two fresh, unambiguous IPC v1 instance 0 clients on node 0, with a one-second timeout per request and no QMUX fallback.

1. Read IMS 0x26, IMSA 0x20 and IMSA 0x21. A transport failure or malformed reply stops the comparison before subscriptions.
2. Request IMS 0x2A and then IMSA 0x22. A framed QMI rejection of 0x2A still allows the second test. Wait two seconds if at least one request is accepted. Repeat the three reads before cleanup.
3. Clear the same flags in reverse order for each accepted or uncertain request, including timeouts. Skip confirmed rejections. Release each opened client even if another cleanup step failed. The callback counts the three indicated IDs without inspecting the payloads.

The [ARM app tests](probe/tests/test_startup.py) check the exact frames through the original 925 QCCI client with a simulated transport. Separate mocked cases cover consent, incomplete lookups, ambiguous endpoints, partial acceptance, invalid replies, an inaccessible indication body and cleanup failures. The app contains no host service advertising code.

### Probe 0.19 on the RM-892

**The immediate return was expected.** The screenshot from the WP8.1 RM-892 matches the [instant-result regression](probe/tests/test_startup.py). All eight requests produced QMI error 3 (internal error). The app waits only if at least one notification request succeeds.

| Step | Observed | Interpretation |
|---|---|---|
| IPC IMS/A | 0/0 | Both clients opened |
| Before and after | 26 Q3, Test ?, 20/21 Q3/Q3 in both samples | Test mode, registration and voice service all remain unknown |
| IMS 2A, IMSA 22 | Q3, Off - for both | Both requests were rejected. Neither needed clearing |
| Wait, Events | 0, 0/0/0 | No two-second pause. These counts cannot test delivery after a successful subscription |
| Rel, Exit | 0/0, 0 | Clean release and complete comparison |

This closes the idle notification experiment. A protocol error does not distinguish a missing backend, a disabled service or a missing prerequisite. We made no attempt to register with a carrier. The next experiments examine the host connection path and a different 925 firmware, without changing the handset.

### How the RM-892 chooses a data profile

The [ARM connection tests](probe/tests/test_connection.py) use the Singapore 925 factory `qcmbb8960.sys` and `qccium8960.dll`. The driver has a path that requests **a nonpersistent 3GPP profile** before it knows the APN for a later connection. The slot number comes from the modem's response. A second profile can therefore have an ordinary driver-related purpose even when no matching Windows Connection Manager entry is visible.

| Factory code in the VM | Observed behavior |
|---|---|
| Initialization, RVA 0xF728 through 0x25260 | WDS 0x27 Create Profile. The encoded fields were type 0 (3GPP), PDP 3 (IPv4v6), APN value `APN` in uppercase and persistence flag 0. No profile number was requested. |
| Response dispatch, 0x167C8 to 0x1EC48 | The factory codec decoded synthetic success replies with different indices. The handler stored the returned index at adapter offset 0x883E. The caller at 0xF73A copied it to 0x8841 and cleared the intermediate byte to 0xff. A synthetic Q3 left the initially unset fallback at 0xff. |
| Selection, 0x242A6 through 0x26D14 | With synthetic profiles `one` IPv4 and `two` IPv4v6 the requested APN and PDP type had to match. Each exact match selected its own slot and skipped the 3GPP modification branch. So did an existing `ims` IPv4 profile requested as IPv4. |
| No match, 0x24414 to 0x1F0AC | The driver prepared WDS 0x28 Modify Profile Settings with the fallback slot and requested APN. Changing the synthetic creation reply from P2 to P3 moved the target with it. A matching APN with a different PDP type also entered this branch. |
| Separate connection builder, 0x5654 to 0x1EDAC | The WDS 0x20 Start Network Interface request carried an IP family and profile indices (tags 0x19, 0x31 and 0x32). Holding these inputs fixed and changing the name from `one` to `ims` gave identical bytes with no APN field. This held for IPv4 and IPv6 with 3GPP slot 1 or 2. |

The [WDS message IDs](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L10926-L10949), [persistence tag 0x8F](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.c#L1504-L1507) and [meaning of zero](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L3300-L3307) are cross-checked against public definitions. The bytes above came from the factory encoder.

These are isolated code fragments. We stop before the queue at 0x7448. The VM supplies adapter state, profile list and settings replies, a missing `LTEAttachAuthType` value and ASCII string helpers. The selector uses the branch that reuses a 3GPP2 value. The simulated P2 and P3 cases each include the newly created placeholder in the list. The response tests inject synthetic wire replies through the stock decoder. No Windows boot, modem transaction or actual storage behavior was observed. A request for nonpersistence cannot establish the lifetime, ownership or contents of a live slot.

As a separate control, feeding the 484-byte structure directly to the factory encoder produced **only** the [APN and IP family fields](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.c#L1000-L1090) for either family. This establishes that the codec can express a request without naming a profile. Modem acceptance, the interface Windows would route through, coexistence with the default data connection and independent teardown remain unverified. We need evidence for these before considering a live bearer test. Even a separate connection would still need IMS proxy discovery, registration and call media.

### What the T-Mobile 925 SIP client does

The [RM-893 tests](probe/tests/test_movial.py) use T-Mobile US product 059S5C4, MainOS 8.10.14226.359. All twelve named imports from `MovialSip.dll` in `IMSService.exe` resolve. The following observations narrow the relevance of that service to a cellular implementation.

* **Media setup.** Starting at RVA 0x2AC5C, the library rechecks WLAN before calling the media subsystem at 0x51000. In the modeled normal radio state, interface flag 1, connection state 5 and score −70 passed at a synthetic threshold of −70. A score of −71, state 2 or flag 0 failed. With the interface absent, a separate monitor passed for values 0 and 3 among 0 through 5. Their meaning is unresolved.
* **SIP headers.** The VM invoked the setter at 0x64858 and executed the header builder from 0x631B8 up to its two SIP handle call sites. With a synthetic WLAN node supplied, current `P-Access-Network-Info` always reported IEEE-802.11. LTE FDD, LTE TDD and GERAN supplied as earlier access appeared only in `P-Last-Access-Network-Info`. An empty earlier value omitted that header. The LTE strings here provide no evidence of an LTE session.
* **Call routing.** The T-Mobile `WMRil.dll` IMS phone dispatcher at 0xF8F50 routed command 0x31 (dial) to a handler and 0x52 (get IMS status) to its default branch. The separate ordinary status path at 0x22D14 returned 0x80004005 on a modeled failed ISIM lookup. With a successful lookup it reached the same WMS 0x48 query seen in the Singapore driver. The settings initializer at 0xA5980 followed its client-open result.

These tests stop before media setup, SIP handle creation, any dial handler or modem I/O. They identify a Windows call integration reference. The tested code provides no demonstrated cellular IMS path or evidence that copying it to the RM-892 would work.

### Probe 0.20 design

[Probe 0.20](https://github.com/marsCatXdu/lumia_stuff/tree/8e11f7c55d9fa73b7a684cca229a6ad54194eec3/volte/probe/) checks the on-disk broadband driver against the factory input and looks for the literal `APN` value paired with IPv4v6. [0.10](#probe-010-on-the-rm-892) checked membership of P1 and P2 only. The [new app](probe/src/profiles.c) reads the list once, reports its full count, then queries up to eight listed 3GPP indices in ascending order. It excludes 0 and 255 and reports partial coverage. Only the WDS 0x2A list and 0x2B settings GETs are in the app. WDS 0x2A is distinct from the IMS notification request with the same number in 0.19.

A matching driver and `P2 OK v4v6 APN` would support the placeholder hypothesis. A match elsewhere would point to a different candidate. No match leaves several possibilities, including a previously reused profile, a failed creation or a profile hidden from this client. An `ims` result would identify a configured string only. Leave all slots untouched. The [app tests](probe/tests/test_fallback.py) use synthetic profiles and include a run through the original 925 QCCI client.

### Probe 0.20 on the RM-892

**All four additional slots have the same placeholder.** The screen returned almost immediately because 0.20 has no observation window. It compared the driver and completed six reads. The [ARM regression](probe/tests/test_fallback.py) reproduces the entire screen using the factory file and synthetic replies.

| Observation | Result |
|---|---|
| Broadband driver on disk | 925 SG MBB same |
| WDS 1.16 | List OK 5 |
| P1 | OK v4 other |
| P2, P3, P4, P5 | Each reported OK v4v6 APN |
| Release, exit | 0, 0 |

`APN` is an exact uppercase value in the APN field. The earlier `other` on P2 was consistent with this result because 0.11 had no category for that value. P1 matched the Internet and attach APN in [0.11](#probe-011-on-the-rm-892). None of these five slots showed the exact string `ims`. That leaves qualified and operator-specific names possible. A profile list says nothing about how many connections are active.

### Four broadband adapters on the RM-892

The [platform and driver tests](probe/tests/test_channels.py) independently check three parts of the Singapore 925 factory image.

1. **Hardware declarations.** In the PLAT partition, `DSDT.AML` is a 77,318-byte ACPI table at partition offset 40,960. Its declared length and checksum match. It declares MBB0 through MBB3 with hardware ID `QCOM2072` and unique IDs 0 through 3. The Nokia MBB registry package maps that hardware ID to `wwan.ndi`, service `mbb` and `qcmbb8960.sys`. Its default interface type is 244.
2. **Allocation.** We ran the original driver allocator at RVA 0x838C in ARM emulation. Four independent synthetic adapter objects obtained indices 0 through 3. A fifth call returned 0xC0000001. Releasing index 2 with the routine at 0x846C let the fifth object acquire 2. The allocator stores its index at adapter offset 0x8870. It does not use the WDS fallback profile byte at 0x8841 as its index.
3. **Endpoint selection.** With a deliberately shuffled list of instances 21, 18, 16, 20, 19, 17, we executed the client setup at 0x6A88 including the original lookup at 0x32D78. It selected instance 16 plus the allocated index. Each adapter requested seven clients, including WDS twice. When instance 16 was removed, index 0 did not silently choose another endpoint. A separate execution from 0x8BB8 passed the same zero-based index in the DMUX open parameters.

| Allocated adapter index | Instance requested for both WDS clients | DMUX index |
|---|---|---|
| 0 | 16 | 0 |
| 1 | 17 | 1 |
| 2 | 18 | 2 |
| 3 | 19 | 3 |

We modeled locks, memory, service discovery, client creation and callback registration. Execution stopped before the later QMUX operation and DMUX open. These are driver choices under controlled inputs. Allocation order need not equal ACPI order. Windows interface indices and modem-assigned profile numbers are separate namespaces.

Together with the [nonpersistent creation path](#how-the-rm-892-chooses-a-data-profile), the results support one fallback profile per broadband adapter. We have not observed boot-time creation replies or proved which adapter owns which profile. P2 through P5 cannot be treated as available for modification. Four adapters also do not imply four simultaneous bearers or any IMS capability.

### Probe 0.21 design

[0.4](#probe-04-with-working-mobile-data) reported a disconnected WDS client on working mobile data. The screen showed the WMS instance, while the WDS instance was absent from the screen. The [0.21 app](https://github.com/marsCatXdu/lumia_stuff/tree/f9a11e2cbde2198d753021d8abbc0b440ddba611/volte/probe/) tests whether a different instance exposes an active session to a fresh client. An independent Windows snapshot gives a control if all four WDS clients report disconnected.

* [Windows](probe/src/iptable.c) uses [GetIfTable2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getiftable2) and [GetIpForwardTable2](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getipforwardtable2). It counts [cellular types 243 and 244](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_if_row2) and those operationally up. For each IP family it counts up cellular interfaces with at least one non-loopback, unexpired /0 route, matching both interface index and LUID. It never selects a route or saves interface identifiers. These tables are separate snapshots. A default route does not prove traffic, preference over another route or reachability.
* [WDS](https://github.com/marsCatXdu/lumia_stuff/tree/f9a11e2cbde2198d753021d8abbc0b440ddba611/volte/probe/src/links.c) accepted only unambiguous transport 1 entries for instances 16 through 19. Each fresh client requests [packet service status](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L2051-L2081) and runtime settings with [mask 0x18001](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L194-L210). It checks only the 3GPP profile index, IP family and IM CN flag. The [factory encoder](probe/tests/test_idl.py) confirms the request and reply layouts. There is no binding, IP family selection or connection request.

An L2 response with P1 would identify an instance reporting the previously observed default profile. If all four report L1 despite an up cellular interface with a default route and a freshly loaded page, changing the instance alone was insufficient. Per-client visibility, IP family and timing would remain possible reasons. If Windows reports no interfaces or access errors, that control is inconclusive. No result here establishes IMS registration. The [ARM tests](probe/tests/test_links.py) include a synthetic second-instance-only connection, original QCCI transport dispatch, missing and duplicate instances, failed reads and client cleanup.

### Probe 0.21 on the RM-892

The phone showed two of eight cellular interface rows up. One up row had an IPv4 default route and none had an IPv6 default route. This does not establish two data sessions, identify the route carrying browser traffic or confirm that a page loaded during this run.

**Only instance 16 was queried.** QCCI returned six WDS entries. The old filter selected one. Its packet status was L1 (disconnected) and its runtime request returned [Q15, out of call](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html). Release succeeded. Exit 1 reflects incomplete coverage. The three `absent` rows were generated locally and provide no evidence that the other instances were unavailable.

The [0.21 test](probe/tests/test_links.py) installed a single simulated QMUX transport and returned six different instance numbers through it. That repeated the app's assumption. To isolate the error we ran the Singapore 925 client and QMUX directory handler in separate ARM VMs. The [new regression](probe/tests/test_transport.py) uses these steps.

1. Run process attach in `qccium8960.dll`. The table at RVA 0xA584 has one IPC entry and six QMUX entries. The latter share functions and have **different contexts** holding instances 16 through 21.
2. Run QCCI service lookup (0x2934, QMUX lookup 0x6A4C). Route version queries to the pinned `qcqmux8960.sys` handler with a synthetic WDS 1.23 cache and deny the simulated IPC open. The transport byte indexes the table. Each WDS record returned version byte 1.
3. Run client initialization (0x1B74) and QMUX open (0x687C). Observe the link passed at 0x58B4 after the code subtracts 16 from the selected context's instance. Simulate the device handle, client allocation, send, replies and transport close. No modem executes in these tests.

| Transport | Instance | Link passed to allocation in 0.22 | Selected by 0.21 |
|---|---|---|---|
| 1 | 16 | 0 | Yes |
| 2 | 17 | 1 | No |
| 3 | 18 | 2 | No |
| 4 | 19 | 3 | No |
| 5 | 20 | Outside tested adapter set | No |
| 6 | 21 | Outside tested adapter set | No |

With synthetic Windows counts matching the phone and **only link 1 connected in the simulation**, 0.21 reproduced the full reported screen. With identical inputs 0.22 reached links 0 through 3 and reported the simulated L2 on 2.17. The phone's six individual endpoint records, actual stack relationships and active link remain unobserved.

### Probe 0.22 design

[Probe 0.22](https://github.com/marsCatXdu/lumia_stuff/tree/7bcecc75cb4f6fbc87619da31e03bc74682cfdf4/volte/probe/) keeps the same two WDS reads per fresh client. It uses each original service record, including its opaque bytes. Only a unique non-IPC candidate with the expected transport, instance and service version is eligible. Unexpected pairs are shown as skipped. No client is opened on 5.20 or 6.21. The [four-adapter experiment](#four-broadband-adapters-on-the-rm-892) motivates the limit. The log retains the three public numeric endpoint fields only.

The Windows check adds counts of the HardwareInterface and FilterInterface flags across the cellular rows. These flags need not partition the rows. [GetIfStackTable](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getifstacktable) supplies direct upper/lower relationships. We count only distinct nonzero ends that are both in the cellular subset and separately count relations with both ends up. The [ARM test](probe/tests/test_channels.py) runs the factory IP Helper copy loop to verify a four-byte header and eight-byte row stride. The tables are read sequentially. A failure to obtain the stack table leaves the WDS reads enabled.

With exactly two cellular rows up, a direct relationship between those rows would support counting the two layers together. Zero such rows would leave their relationship unresolved. Neither outcome maps an interface index to an adapter, profile or IMS bearer. If all four new clients return L1 during working LTE data, changing only the instance is insufficient. The next useful control is the Windows view of the existing connection, without starting a new session.

### Probe 0.22 on the RM-892

**The phone exposed a live data connection to a fresh WDS client.** Channel 4.19 reported L2, profile P1, IPv4 and IM CN flag 0. The earlier 1.16 result described a different channel. It is no longer necessary to explain that result by assuming the OS hides all active sessions from new clients.

| Read | Observed | Interpretation |
|---|---|---|
| Cell up/all, HW, Filter | 2/8, 0, 4 | Two cellular rows were up. Four rows carried the filter flag. No row had the hardware flag. The flags describe Windows interface rows. They cannot count physical devices. |
| Stack up/all, Default v4/v6 | 1/4, 1/0 | The only two up rows formed a direct upper/lower pair. One up row carried an IPv4 default route. The counts are consistent with a single layered data path. They do not identify the route taken by a given packet. |
| QMUX, WDS | 4, 6 | All four target pairs passed the check. Entries outside the target set were left alone. |
| 1.16, 2.17, 3.18 | Each L1 Q15 | Each reported disconnected and out of call. These values apply to the sampled channels. |
| 4.19 | L2 OK P1 F4 I0 | The [WDS runtime](probe/src/links.c) response named the same slot as the [earlier default and attach checks](#probe-011-on-the-rm-892). This is a snapshot. Neither the association with 4.19 nor the contents of P1 are guaranteed to persist. |
| Rel, Exit | OK, 0 | All opened clients released and all requested comparisons completed. |

The [screen regression](probe/tests/test_transport.py) reproduces the observed counts and responses from synthetic records. The Windows and WDS reads were sequential. Their agreement gives no direct mapping from a Windows interface identifier to 4.19. The zero IM CN flag is a field on P1. It does not report the phone's IMS registration state or exclude a separate IMS connection.

### Probe 0.23 design

The early [IMS route comparison](#rm-892-handset-results) used IPC and QMUX 1.16. The [directory experiment](probe/tests/test_directory.py) showed a shared version cache. That cache does not tell us whether individual service requests depend on the link. [0.23](https://github.com/marsCatXdu/lumia_stuff/tree/b54f87d51946e1480ae7ee43381478f1d42d657c/volte/probe) compares the same small set of reads on the current WDS-connected route **A** and a disconnected control **C**. Neither route is assumed to host a separate IMS server.

1. Read WDS status (0x22) on 1.16 through 4.19. Request runtime settings (0x2D) on every connected target only. Require exactly one L2 and three L1 observations before assigning roles. Select 1.16 as the control unless it is connected, in which case select 2.17.
2. Look up each service independently for each role. Preserve the returned transport, version, instance and opaque address. Reject conflicting, duplicate or incomplete mappings. No fallback to IPC. For each service query A first and C second. Release each client before opening the next.
3. Repeat the WDS pass and compare all four states, active profile, family, IM CN, PCO and proxy counts. Equal end points do not exclude a brief transition. Missing required fields or changed results weaken the comparison. The app does not check network reachability.

| Service | GETs in hexadecimal | Values retained |
|---|---|---|
| WDS 01 | 22, 2D | Link, 3GPP slot, IP family, IM CN, P-CSCF via PCO, counts of proxy IPv4 addresses, IPv6 addresses and names |
| IMS 12 | 26, 37 | Registration manager test mode and QIPCALL VoLTE flag if supplied |
| IMSA 21 | 20, 21 | Legacy registration bit, registration status, voice status and voice access technology |
| WMS 05 | 48 | Messaging transport registration field or an error. This field alone cannot establish voice service. |

The [mask](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/flags.WdsRequestedSettings.html) is 0x19C01. It adds 0x400, 0x800 and 0x1000 to 0x18001. The [factory encoder test](probe/tests/test_idl.py) checks the seven request bytes and the response with IPv4, IPv6 and two name entries. A missing list remains unknown. An empty list counts as zero. The code validates lengths and discards the entries without logging, resolving or contacting them.

In the [ARM experiment](probe/tests/test_active.py) the original client runs through QMUX allocation at 0x58B4. At the Windows call at 0x597A the test captures the service and zero-based link. With 4.19 active, service IDs 18, 33 and 5 requested link 3 and then link 0. The version cache, device handles, allocation replies, sends, modem replies and transport close are simulated. The tests cover a case where only A supplies fields and another where A and C return identical errors.

**Decision rule.** Usable fields on A alone would justify repeating the comparison across a naturally changed channel assignment. Identical Q3/Q213 from IMS and Q3/Q3 from IMSA on a stable pair would weaken the wrong-channel explanation. In that case, prioritize the host data activation and modem IMS prerequisites over more channel permutations. A proxy count above zero would warrant checking how the existing data path obtained it. A missing or empty list says little about what a dedicated IMS bearer could receive. No result from these requests proves carrier acceptance, a working voice path or a completed LTE call.

### Probe 0.23 on the RM-892

**Close the active-versus-idle experiment.** The phone returned the exact screen in the [baseline case](probe/tests/test_active.py). The test used simulated replies, so this agreement checks the interpretation of the screen. Only the handset observation supplies evidence of actual modem behavior.

| Observation | What it establishes |
|---|---|
| WDS 1/1/1/2, active 4.19, control 1.16 | P1 was connected over IPv4 on 4.19. The initial and final samples matched. |
| I0, PCO0, Proxy 0/?/0 | P1 reported IM CN and P-CSCF via PCO flags clear. Its IPv4 proxy and name lists were empty. The IPv6 list was unavailable. |
| IMS Q3/Q213 on both | Neither the registration manager test flag nor the VoLTE setting was obtained. |
| IMSA Q3/Q3 on both, WMS Q52/Q52 | Registration and voice status remain unknown. Neither messaging query supplied a registration field. |
| End same, Rel OK, Exit 0 | The comparison completed and released its clients. None of these completion indicators reports successful IMS registration. |

Choosing the link carrying Internet traffic did not resolve the errors. No IMS connection or SIP registration was requested. There is no evidence here of a carrier rejection. Leave P1 and the four [temporary profile candidates](#probe-020-on-the-rm-892) unchanged.

### Next milestone on WP8.1

**Can the RM-892 obtain an IMS connection and discover the operator's SIP proxy while ordinary data stays up?** This is the next decision point. Further status-only builds need a new hypothesis. [GSMA IR.92 section 4.4](https://www.gsma.com/newsroom/wp-content/uploads/IR.92-v18.0.pdf#page=49) describes proxy discovery on the IMS connection. A zero count on the ordinary Internet connection cannot settle this question.

1. **Build and test the connection lifecycle offline.** The [925 encoder](probe/tests/test_connection.py) can represent an explicit APN and IP family. That experiment did not establish a way to request proxy discovery or route traffic. Check how the factory connection path supplies the P-CSCF request and how it identifies the new session. Model success, local rejection, network reason codes, timeout, cancellation and losing the client. Verify cleanup of only the session created by this test. A client release alone is insufficient evidence of session teardown. Do not use the driver's fallback path that may rewrite an existing profile.
2. **Make one controlled connection attempt only after those checks.** A working SIM in a supported handset is a useful control. If the carrier requirements are unknown, treat the APN and IP family as test assumptions. The live test requires a separate opt-in build. Record whether the request reached the modem, any reported network reject cause, the new session's IP family, proxy counts and route isolation. Confirm the original data path survives and the experimental session is gone. An ambiguous timeout or an unexpected change to P1 stops the test. Do not automatically retry.
3. **Decide whether to pursue native IMS.** A distinct IMS session with a usable proxy is a connectivity result. Look for a genuine modem registration transition or a traceable SIP registration exchange. If the modem still returns only errors, evaluate a host IMS client against supported SIM authentication and media interfaces before committing to it. If those prerequisites are unavailable, stop the WP8.1 software-only route pending new evidence. No generic APN change fixes the [stock driver's missing switch](#can-the-factory-radio-driver-handle-the-voice-switch).
4. **Defer dialer work until registration.** After registration and voice service availability, test outgoing and incoming calls with two-way audio over LTE. The [offline dial experiment](#outgoing-voice-from-windows-to-qmi) covers serialization only. Treat Windows dialer integration as a separate task.

### Probe 0.24 design

**Initial design.** [Probe 0.24](https://github.com/marsCatXdu/lumia_stuff/tree/ea9c8c6818b6c2c5ee0ca8cfe48ab804dbc8c2f9/volte/probe) implements a single opt-in connection attempt. See the [handset result](#probe-024-on-the-rm-892). It deliberately tests one hypothesis, APN `ims` over IPv6. The operator's configuration has not been verified. Even a successful VoLTE call with the same SIM on another device would not determine the accepted profile, family or device policy. No operator identifiers are required. There is no automatic retry, IPv4 fallback, SIP traffic or dialer change.

**Why create a profile?** The [factory connection experiment](probe/tests/test_connection.py) produced a Start request containing profile indices and IP family. Its fallback creation used a placeholder and its later modification could target a driver-owned slot. Neither output demonstrated a P-CSCF discovery request. The [925 encoder tests](probe/tests/test_idl.py) now verify the exact Create, Get, Start, runtime, Stop and Delete layouts used by the [trial](probe/src/session.c). The IM CN flag and P-CSCF request via protocol configuration options belong to the new profile. The factory encoder accepts the fields. Only a real modem and network can show how they act on them. See the public [WDS Start and Stop](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wds.json#762), [profile fields](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wds.json#1099) and [client family](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wds.json#2030) definitions.

| Phase | Required evidence and action |
|---|---|
| Consent and initial state | The explicit Start button launches the worker. Require a local log, NAS 0x24 registered with packet attachment, LTE and a [home indicator](https://distributions.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.NasRoamingIndicatorStatus.html), and an empty VOICE 0x2F call list. Require the four observed WDS links 1/1/1/2, P1 IPv4 with IM CN clear on 4.19, one up cellular interface with an IPv4 default and none with an IPv6 default. |
| Prepare | Select IPv6 on a fresh 1.16 WDS client using 0x4D. Verify link down and precisely 3GPP slots P1–P5. Request creation (0x27) with a per-run label, IPv4v6 PDP, APN `ims`, tags 0x1F and 0x22 set, and 0x8F zero to request nonpersistence. The modem assigns the slot. No Modify request exists in the trial. |
| Confirm ownership | Require a returned 3GPP slot in 6–254, the original set plus exactly that slot and matching label and APN via 0x2B. Check PDP and both flags. Repeat the profile checks, P1, Windows route, LTE, idle calls and target status before Start. Check the target through the IPv6 client and a separate default client. |
| Connect | Send 0x20 once on that client with the explicit APN, IPv6 and new slot. Retain only numeric failure causes from tags 0x10 and 0x11. A successful result requires a valid session handle. Inspect 0x22 and 0x2D with mask 0x19D09, then sample the Windows route and P1 again. Check the returned slot, APN equality, family, address presence, flags and proxy counts. |
| Stop and remove | Even when runtime reads fail, issue 0x21 on the same client with its returned handle. Require Stop success and disconnection. After a definite rejection check down without sending Stop. Recheck both target views and the inventory, slot label and APN before 0x29. Verify return to P1–P5, release clients and check the four links and Windows interface again. |

**Failure boundaries.** On an ambiguous allocation, missing handle, Start timeout, failed Stop or uncertain ownership, the app avoids speculative cleanup. There is no global stop and no deletion by guessed slot. A lost reply can leave a connection or profile behind. An unexpected change to P1 or the Windows default interface raises Exit 4 even when Stop and Delete succeeded. A fresh client, label and status snapshots cannot lock the modem against another Windows client, guarantee nonpersistence or rule out brief outages. The post-test list verifies indices only. Proxy counts cannot establish a usable route to a proxy.

[Session tests](probe/tests/test_session.py) run the compiled ARM app against a simulated modem and Windows APIs. The optional tests run the original RM-892 QCCI and QMUX code up to simulated device I/O. They cover a successful exchange, a rejected request and a lost Start reply after simulated activation. Other cases include cancellation, roaming or missing status, a busy target, changed ownership, malformed replies, delayed disconnect, failed cleanup and changes to the original data path. The [wire tests](probe/tests/test_idl.py) independently compare synthetic fixtures with the original encoder. None of these exercises a physical radio or establishes carrier acceptance.

**Decision rule.** Only a clean Exit 0 plus working ordinary data justifies testing how Windows could reach the reported proxy. Exit 1 calls for reviewing the exact gate. Exit 2 calls for interpreting the returned reason and its domain before attributing any failure to the network. Exit 3 calls for checking the missing runtime evidence. Exit 4 or an interrupted run stops live testing until the original state is understood. Registration and two-way LTE voice remain separate milestones.

### Probe 0.24 on the RM-892

**The modem accepted the profile, then returned a failure for the data connection.** Browsing worked before and after this run. There was no measurement of user traffic during the attempt.

| Handset result | What it establishes |
|---|---|
| `IMS v6 1.16`, `Gate OK`, `Temp OK P6 Verified 1` | The modem allocated P6. Readback matched the per-run label, APN, PDP type, P-CSCF request and IM CN flags. |
| `Start Q14`, `Reason 1 2/204` | WDS Start failed. Basic reason 1 is unspecified. Verbose type 2 is internal, code 204 (0xCC) is unknown cause. The reply supplied no 3GPP reject cause. |
| `Stop - Down 1`, `Drop OK List 1` | No successful handle was returned, so Stop was skipped. The target reported disconnected. The modem acknowledged deletion of P6 and the original P1–P5 index set was observed. |
| `P1 OK Route OK`, `Rel OK`, `Exit 2` | The ordinary data checks and client releases passed. Exit 2 records the Start failure. |

The code namespaces matter. See [QMI error 14](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/error.ProtocolError.html), [basic reason](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsCallEndReason.html), [verbose type](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsVerboseCallEndReasonType.html) and [internal code](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsVerboseCallEndReasonInternal.html). A [Qualcomm WDS header](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L1576-L1578) gives the same meaning for 0xCC. The screen cannot identify the failing layer, whether an over-the-air request occurred or whether the network would allow the requested APN. No proxy data, registration result or voice capability follows from this run. A [synthetic test](probe/tests/test_session.py) reproduces the visible fields and the skipped Stop. The original wire response was not captured.

### Probe 0.25 design

**Test whether the origin of the data call matters.** On the Start request the [0.25 app](https://github.com/marsCatXdu/lumia_stuff/tree/0e507d30160cb633ef6109f8684bf32b4d208de7/volte/probe) adds just the call type field `35 01 00 01` (hex). It keeps the explicit `ims` APN, IPv6, 1.16, the new 3GPP profile and its requested settings. [Call type 1](https://freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsCallType.html) denotes an embedded application on the phone. The [public service definition](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L1493-L1503) describes laptop as the default when omitted. Which default the live firmware applied to 0.24 is unknown. This field describes a packet data request and has no voice dialing function.

**Factory evidence.** In the pinned RM-892 broadband driver, the isolated initialization fragment at RVA 0x48980 clears the adapter word at offset 0x9148. In the [modeled Start builder](probe/tests/test_connection.py), the path through 0x1EFC8 sets the validity byte at 0x1DC. The initialized word leads to value 1 at 0x1E0. Seeding the word with 2 instead changes just the encoded call type to 0. Later Windows writes to that word were not observed. No adapter state is written by the phone app. The factory builder also includes authentication, technology and 3GPP2 fields and omits the inline APN in this fixture. Those differences remain outside the comparison.

**Backoff and elapsed time.** WDS [0x6C](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L9845-L9913) reads 3GPP throttling information before profile creation. After a definite failure it runs again only if the link reports disconnected. The parser skips APN strings. An active flag or a nonzero remaining timer on either family for any entry blocks profile creation. An unrelated APN can therefore block the trial. A malformed reply, transport failure or unexpected QMI error also blocks it. An omitted optional list or unsupported query (Q71/Q94) leaves status unknown and permits the same single attempt as 0.24. Nothing clears a timer. The second read cannot cause a retry or cancel cleanup. The app times the synchronous Start call with a wrapping tick counter. It includes local processing and scheduling. No elapsed-time threshold can establish network involvement.

[ARM tests](probe/tests/test_embedded.py) exercise the previous lifecycle cases, both versions of the 2/204 screen, timer wrap, malformed or absent throttle lists, and failed diagnostic reads after rejection. The [factory encoder](probe/tests/test_idl.py) checks the Start, failure and throttle fixtures. See the subsequent [0.25 handset result](#probe-025-on-the-rm-892).

**Interpretation.** A repeated 2/204 means the added field was insufficient in this run. It would leave APN, address family, channel and modem policy unresolved. A new verbose type 6 would supply a 3GPP cause to interpret. A successful Start still requires runtime checks, cleanup and a browsing check. Even Exit 0 leaves proxy reachability, IMS registration and voice untested. Never loop retries after a rejection.

### Probe 0.25 on the RM-892

**Explicit embedded call type did not resolve the observed failure.** The [0.25 app](https://github.com/marsCatXdu/lumia_stuff/tree/0e507d30160cb633ef6109f8684bf32b4d208de7/volte/probe) reached Start on 1.16. The same basic and verbose codes appeared in both handset trials.

| Observation | 0.24 | 0.25 |
|---|---|---|
| Requested family and data call type | IPv6, type omitted | IPv6, embedded (1) |
| Temporary profile | P6 verified | P6 verified |
| Start, basic and verbose result | Q14, 1, 2/204 | Q14, 1, 2/204 |
| Elapsed Start time | Unmeasured | 15 ms |
| Reported 3GPP backoff before and after | Unmeasured | 0/0 |
| Target disconnected, deletion acknowledged, P1–P5 restored | Yes | Yes |
| Sampled P1, cellular default interface and client releases | Passed | Passed |
| Independent browsing check | Working before and after | Unreported |

The time measures one synchronous request on the phone, including local scheduling. A short interval is compatible with a local failure. It cannot establish the absence of radio signaling. The two returned backoff lists showed no active flags or nonzero timers. They cannot exclude other policy decisions. [Internal 204](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.WdsVerboseCallEndReasonInternal.html) leaves the cause unknown. No successful handle was returned, so skipping Stop was expected. There is no registration or proxy result. The [screen regression](probe/tests/test_embedded.py) uses synthetic fields and a 15 ms tick difference. It checks interpretation only.

### Probe 0.26 design

**Can the same profile start an IPv4 session?** The working Internet session on 4.19 establishes an IPv4 control. The IMS APN, allowed family and secondary-session policy are still unverified. The [factory builder comparison](probe/tests/test_connection.py) holds a synthetic slot, dual-stack PDP type and APN fixed. Switching the family selector changes only the IP family field in the resulting Start message. The [encoder test](probe/tests/test_idl.py) checks the exact trial bytes separately. The factory builder and trial differ in other respects, including the inline APN.

| Field | 0.25 | 0.26 |
|---|---|---|
| Trial client WDS 0x4D, tag 0x01 | 6 | 4 |
| Start 0x20, tag 0x19 | 6 | 4 |
| Start APN, embedded type, 3GPP slot | `ims`, 1, newly assigned | Same selection |
| New profile requested | IPv4v6 with IM CN and P-CSCF via PCO | Same settings, new per-run label |
| Required runtime address and proxy list | 0x25 and 0x2E | 0x1E and 0x23 |

The [runtime tags](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/tags/1.34.0/data/qmi-service-wds.json#1724) describe what was returned for this client. Success requires a matching profile, APN and family, IPv4 address presence, both flags and a nonempty IPv4 proxy list. All-zero and all-ones IPv4 placeholders cannot satisfy the checks. IPv6 fields cannot substitute for IPv4 fields. The modem may negotiate differently from the client request. A successful result would still leave proxy routing and IMS registration open.

**Additional guards.** The 0.25 handset supplied the optional backoff list. This version requires a valid list with all flags and timers clear before creating a profile. The [session code](probe/src/session.c) also checks IPv6 on separate short-lived 1.16 clients before creation, before Start and before deletion. These clients cannot issue a Start. A busy or unreadable target blocks the respective step. A failed ownership or final idle check can leave a profile requiring review. Only one Start is possible. There is no second-family fallback, throttling reset or change to existing profiles.

**Decision rule.** If the same internal failure repeats, stop live family trials. The next useful work is an offline comparison of profile selection and the factory Start path, including the separate APN override and 3GPP technology selection. A different verbose type requires interpreting its own cause namespace. For a successful Start, first verify cleanup, browsing and the family-specific runtime evidence. [0.26 tests](probe/tests/test_ipv4.py) are offline only.

### Probe 0.26 on the RM-892

**The modem returned a connected IPv4 session on the new profile.** The [0.26 build](https://github.com/marsCatXdu/lumia_stuff/tree/e27ada590a40e911a2e179a1d0e96a232d76321e/volte/probe) used the same embedded call type and channel as 0.25. Changing the requested family from IPv6 to IPv4 coincided with the first successful Start. These were separate runs. The result does not establish why IPv6 failed or which network services are reachable.

| Screen field | Observation | Interpretation |
|---|---|---|
| Gate, Limit, Temp | OK, 0/-, P6 verified | Preflight passed. The new profile read back with both requested flags set. The post-rejection backoff check did not run. |
| Start, L2, runtime | OK in 156 ms, connected, OK | WDS returned an owned handle and accepted the runtime read on 1.16. |
| IMS, P, F, IP | 1, 6, 4, 1 | Runtime APN matches `ims`, the slot matches P6 and a candidate IPv4 address is present. |
| PCO, IM | 1, 0 | P-CSCF information was requested via PCO. The runtime IM CN flag is clear despite the profile setting. |
| Proxy 4/6/N | 0/?/0 | Empty IPv4 and name lists. No IPv6 list was reported. |
| Stop, Down, Drop, List | OK, 1, OK, 1 | Stop succeeded for the owned handle, the link went down, the new profile was removed and the original indices returned. |
| P1, Route, Rel | OK, OK, OK | Sampled primary WDS status, Windows default cellular interface and client release checks passed. |

**Why Exit 3?** The [0.26 gate](https://github.com/marsCatXdu/lumia_stuff/blob/e27ada590a40e911a2e179a1d0e96a232d76321e/volte/probe/src/session.c) requires both IM CN set and a nonempty IPv4 proxy list. Neither condition passed. The [screen test](probe/tests/test_ipv4.py) reproduces the 11 rows using synthetic replies. It cannot reconstruct the underlying packets. The screen does not verify web access after this run.

The [WDS runtime definition](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L6340-L6359) distinguishes the PCO request flag from the returned lists. The [IM CN field](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L6410-L6416) supplies a boolean. Neither flag measures registration. WDS alone cannot establish the contents of the over-the-air request, network policy, Windows access to the session, or an IMS service on the far end.

### Probe 0.27 design

**Can the host see the address, and do the proxy lists change within four seconds?** [GSMA IR.92 section 4.4](https://www.gsma.com/newsroom/wp-content/uploads/IR.92-v17.0-1.pdf#page=49) describes proxy discovery during connection establishment. The later reads test for a delay in local reporting. No timer in that specification predicts a late result.

1. Use the same 1.16 IPv4 Start bytes and temporary profile settings as 0.26, with a fresh label and a modem-assigned slot. Retain the positive backoff check, separate IPv6 guards, ownership checks and single Start limit.
2. [Sample one handle](probe/src/session.c) immediately, then near 1 and 4 seconds from the start of observation. Each sample validates link, slot, APN, family and address before counting. The trial runtime mask stays `0x19D09`. For P1 on 4.19, add only the address bit to get `0x19D01`. The [factory codec test](probe/tests/test_idl.py) checks this request. Compare addresses in memory and clear the comparison fields. The output contains counts, flags and status only.
3. Compare both addresses with the same [Windows IPv4 table](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getunicastipaddresstable). [The reader](probe/src/iptable.c) requires a preferred address with nonzero valid lifetime on an up cellular interface matching both index and LUID. It converts between the WDS integer and socket network order, following [qmicli](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/master/src/qmicli/qmicli-wds.c). [ARM tests](probe/tests/test_channels.py) check the 925 DLL export, table offset, row size, IPv4 bytes, LUID, lifetime and address state. API access in the phone app still requires a live check.
4. After three valid samples with intact primary and default interface checks, read IMSA registration and service status on 1.16 if time permits. The app only queries status. A successful reply cannot identify which session IMSA uses. A QMI error leaves status unknown. The probe sends no SIP, DHCP, DNS or test packets.
5. Abort observation on a failed trial check, loss of P1 or default interface continuity, or excessive elapsed time. The six-second checks limit additional work between steps. They cannot interrupt synchronous driver calls. With a valid Start handle, every return from observation leads to the scoped Stop. An ambiguous Start still forbids guessing a handle or deleting the potentially active slot.

**How the next result changes the work**

| Result with clean teardown | Next decision |
|---|---|
| P1 consistently matches the default cellular interface, the trial IP differs and matches another up cellular interface | Investigate whether an app can bind locally to that address. Address presence alone cannot prove routing or connectivity. |
| P1 matches, the trial IP differs and is never listed | Investigate how the factory mobile broadband driver publishes a context to Windows. Defer a host SIP client. |
| Missing positive control, inaccessible table or identical addresses | The host test is inconclusive. Check the address representation and interface mapping offline. |
| Proxy list becomes nonempty | Preserve timing and address-family evidence. Treat the values as candidates until the host path is understood. |
| Lists remain empty | Stop extending the delay. Compare profile selection, the inline APN and proxy request handling with the factory connection builder offline. A zero count cannot attribute refusal to the operator. |

[0.27 tests](probe/tests/test_settle.py) use synthetic device I/O, including when running the original QCCI and QMUX binaries. They cover a delayed proxy, address ambiguity, optional status failures, stale rows, privacy, a changing default interface and uncertain cleanup. No registration attempt or phone call is part of this experiment.

### Probe 0.27 on the RM-892

**The modem reported an address that Windows did not list on an eligible cellular interface.** [0.27](https://github.com/marsCatXdu/lumia_stuff/tree/d2e873f91157f265ba2396c0bf4e97e0e64e7a6a/volte/probe) repeated the 0.26 embedded IPv4 Start with one temporary IPv4v6 profile. The app sampled one handle three times. The last WDS read finished 4,062 ms into observation.

| Screen | Interpretation |
|---|---|
| Start OK 250 ms, Read 3 | Each accepted read reported a connected link, P6, APN `ims`, IPv4 and a candidate address. |
| PCO 111, IM 000 | The P-CSCF via PCO request flag stayed set. The runtime IM CN flag stayed clear. |
| Proxy4 0/0/0, N 0/0/0, V6 ?/?/? | Three empty IPv4 and name lists. No IPv6 list was supplied. |
| Win P1 111 P6 000, Eq 000 | Each control IP matched a preferred address on the default cellular interface. P6 differed from P1 in each pair. No preferred P6 match appeared on any up cellular interface visible to the process. |
| IMSA Q3/Q3 | Both status requests failed while P6 was active. Registration and voice status remain unknown. |
| Exit 3, Stop OK, Down 1, Drop OK, List 1, P1 OK, Route OK, Rel OK | Runtime IM CN and IPv4 proxy criteria for Exit 0 failed. The scoped teardown and sampled primary checks passed. |

The [screen regression](probe/tests/test_settle.py) uses synthetic data and a modeled clock. The later reads showed no new proxy information during the observation window. It cannot exclude a different interface, compartment, transient address or hidden proxy information. It does not establish which network service accepted the APN or whether web browsing worked after the test.

### How the 925 reports a link to Windows

**A WDS connected indication alone did not raise the Windows link in the modeled path.** The [ARM replay](probe/tests/test_publication.py) runs the pinned Singapore RM-892 `qcmbb8960.sys` and captures the driver's call to [NdisMIndicateStatusEx](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/ndis-status-link-state). The same synthetic IPv4 connected indication enters the driver's own WDS decoder in each case. The experiment varies what happened before that indication.

| Driver input | Completion event | Runtime query from worker | Link up |
|---|---|---|---|
| Idle adapter, indication alone | Wait timed out | None | No |
| Driver Start builder and successful response with no Windows request object | Wait timed out | None | No |
| Same successful response with [OID_WWAN_CONNECT](https://learn.microsoft.com/en-us/windows-hardware/drivers/network/oid-wwan-connect) object and an IPv4 runtime reply | Signaled | WDS 0x2D, mask 0x310 | Yes |
| Same Windows path with runtime timeout, Q15 or success missing the address | Signaled | WDS 0x2D, mask 0x310 | No |

1. The driver Start builder at RVA 0x1EDAC stores adapter state 1 at +0x380. The 0x20 response dispatcher at 0x167C8 calls 0x1F830. In the successful IPv4 request case it stores state 2 and signals the event at +0x9060. With the request pointer absent the response follows a different branch.
2. A WDS 0x22 connected indication at 0x169F8 signals +0x8D34. The worker at 0xFF50 selects this IPv4 event and waits for +0x9060 at 0x1018A. The replay assigns timeout to a wait for an unsignaled event. The branch at 0x1026A also requires state 2.
3. The resulting 0x10450 path calls 0x1D550 for runtime settings. The factory request [mask](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L5994-L6006) covers DNS, IP address and gateway information. It omits the proxy list bits. The response handler at 0x1D6F4 stores the synthetic IPv4 address in network order at +0x8E9C. The worker calls 0x10848 and reaches NDIS status 0x40010017 with media state 1.

The replay supplies adapter fields including the address-copy flag, models waits, strings, the queue and kernel services, and stops at the status boundary. It does not boot Windows or prove actual IP assignment, routing, socket access or delivery of a raw client event to the miniport. The model explains a plausible reason for the P1/P6 split. It cannot explain why the modem returned empty proxy lists.

### Profile selection before Windows activation

The [same test](probe/tests/test_publication.py) also runs the connection provider in a separate ARM VM. Starting with a synthetic version-2 cellular record and the APN `ims`, `CmCspWwan.dll` at 0x1FDA4 maps protocol values 0, 1 and 2 at +0x29C to [WWAN IP types](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/wwan/ne-wwan-_wwan_ip_type) 1, 2 and 3 in a revision-2 connect body. It rejects 3 as the input protocol. The harness supplies the activate command and passes the body to the miniport's input parser at 0x24206. It then runs the 3GPP selector with synthetic P1 data, P2–P5 placeholders and P6 `ims`.

| Windows IP type | P6 PDP type | Modeled 3GPP result |
|---|---|---|
| 1, IPv4 | 3, IPv4v6 | No match. A WDS 0x28 request would target the cached fallback, with PDP 0 and APN `ims`. |
| 1, IPv4 | 0, IPv4 | Reuses P6 without that modification. |
| 3, IPv4v6 | 3, IPv4v6 | Reuses P6 without that modification. |

Changing the simulated fallback from P2 to P5 moved the attempted modification with it. Both tests stopped before the command queue. The actual fallback index is unknown. The harness models other selection state and holds the 3GPP2 branch on reuse. It cannot guarantee a future Windows request will leave existing slots intact. Do not issue a Windows activation on this evidence alone.

### Probe 0.28 design

**Will the modem accept and use an explicit IPv4-only temporary profile with both IMS requests?** A Windows IPv4 request needs that match in the modeled 3GPP path. The change also tests whether the profile family affects proxy reporting on this handset.

The [wire change](probe/src/session_fields.c) is the temporary 3GPP profile [PDP type](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L2735-L2741) from 3 to 0. The per-run label changes as usual. The profile must explicitly return type 0 before Start, including on the second verification. The [codec test](probe/tests/test_idl.py) checks that zero survives encoding. [App tests](probe/tests/test_ipv4_only.py) require the same IPv4 Start bytes for the assigned slot as 0.27, plus refusal for missing, malformed or mismatched type on either read. They cover ownership, cancellation, late replies and teardown under simulated I/O.

The [APN field description](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L1355-L1369) says the inline APN is ignored when a 3GPP profile is supplied. Keep that field fixed. The app makes no CM activation, existing profile edit, route change or SIP request. The three measurements and cleanup rules remain unchanged. The Windows address check may still show no match for P6.

**Decision rule.** A checked P6 with three valid reads establishes the profile prerequisite even if Exit 3 repeats. If proxy information stays absent, stop varying Start parameters and delay. Work offline on how the Windows provider chooses a separate adapter and on the unresolved proxy discovery path. A proxy candidate still needs a usable host data path. No result here proves IMS registration or VoLTE.

### Probe 0.28 on the RM-892

**The modem accepted the IPv4-only profile. The address still did not appear in the sampled Windows table.** [0.28](https://github.com/marsCatXdu/lumia_stuff/tree/d448bcf2a6ba86de6c99dc8e735117a5b35d131a/volte/probe) passed both profile checks before Start. The reported start time was 281 ms. All three samples completed over an observation window of 4,062 ms. The [screen regression](probe/tests/test_ipv4_only.py) reconstructs the display from synthetic inputs.

| Observation | Interpretation |
|---|---|
| Win P1 111 P6 000, Eq 000 | P1 differed from P6 at each sample. Only P1 matched the Windows check. The screen cannot show whether either address varied over time. |
| PCO 111, IM 000 | The P-CSCF via PCO request flag stayed set. The runtime IM CN flag stayed clear. |
| Proxy4 0/0/0, N 0/0/0, V6 ?/?/? | Both IPv4 and name lists were empty. No IPv6 list was reported. |
| IMSA Q3/Q3 | Neither status query succeeded. Registration and voice availability remain unknown. |
| Exit 3, Stop OK, Down 1, Drop OK, List 1, P1 OK, Route OK, Rel OK | The runtime criteria failed. The teardown and sampled primary checks passed. Web access after the run was not measured by the app. |

The earlier dual-stack result and this IPv4-only result agree on all three samples. Further direct Start variations are on hold. Two problems remain independent. Windows needs an interface usable by the application. IMS also needs a usable proxy and registration path. Nothing here identifies a carrier rejection or establishes an IMS voice bearer.

### How Windows chooses a WWAN device

The [provider replay](probe/tests/test_activation.py) runs the original RM-892 **CmCspWwan.dll** at RVAs 0x1E130, 0x2A448 and 0x2A4D0 with a synthetic device pool. In the allocation path at 0x1D0D6 the caller passes 1. A caller passing 0 can retrieve an existing reference without reserving a new one.

1. If the connection already holds a pointer at +0x2C, the provider returns it. Changing a connection's APN would give no assurance that the provider would pick a spare.
2. On an unassigned connection, the picker walks the table at pool +0xA0, stride 0x48, count at +0x98. It chooses the first row with +0 clear, +0x30 nonzero, +0x34 equal to the connection's key at +0xC20 and +0x38 equal to 1. Under the pool lock it sets +0 to 1. The original release helper clears that field.
3. If no row qualifies, the wrapper requests a refresh and tries once more. In the all-busy case the second scan returned null and the original reservations remained intact. A modeled refresh that made a matching row eligible let the second scan succeed.

The test models the critical sections and refresh action and skips name conversion. These are provider-local rows. The tests do not establish the mapping from a live row to a particular QMUX transport. An idle WDS link alone does not establish that the provider can reserve it. A future activation needs a distinct connection object and a verified spare.

### Why a matching P6 is insufficient

**The stock LTE path can prepare a write to a second profile family even with an exact P6 match.** The [activation replay](probe/tests/test_activation.py) replaces the earlier forced reuse branch with a synthetic WDS 0x6B response. It runs the driver's own wire decoder, response handlers, both profile searches and command builders. The first Start or Modify is intercepted before the driver queue runs. All slot numbers and responses below are synthetic.

| Inputs to the pinned miniport | First proposed command |
|---|---|
| P6 missing, unreadable or dual-stack for Windows IPv4 | WDS 0x28 Modify, type 0, cached 3GPP fallback |
| P6 matches. Type 1 list empty, only a placeholder, wrong family, different case, disabled or settings read fails | WDS 0x28 Modify, type 1, cached 3GPP2 fallback |
| P6 matches. Type 1 also contains an eligible exact match | WDS 0x20 Start, IPv4, 0x31 selects P6 and 0x32 selects the matching type 1 row |
| Both match but a peer already owns the requested connection ID | The driver returns 0xC0040003 before Start |
| P6 matches, second match missing, same ID collision | Type 1 Modify is prepared **before** the ID collision check |

The firmware traces explain this behavior.

- The driver dispatches 0x6B to 0x1E680. One [3GPP LTE record](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L757-L792) with network 0, RAT mask 0x20 and service option mask 0 reaches 0x27738. It stores 1 at adapter +0x8FF4 and 0x20 at +0x8F20. The earlier 3GPP-only test set +0x8FF4 to 2 to isolate one branch.
- The activation path at 0x240FC consumes an IPv4 connection body from the factory provider with a modeled ID and command. At 0x242BC it searches the type 0 list. With the LTE state above, 0x242CE also takes the path through a type 1 search. Each search runs 0x26D14, the stock 0x2A/0x2B request builders and the driver's WDS reply handlers. The fixture uses ordinary APN comparison and default policy fields.
- The type 1 [APN and PDN type](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L5082-L5102) TLVs are 0xA1 and 0xA2. The run matches lowercase `ims` and PDN 0. The optional enabled TLV 0xA9 excludes an explicit zero. The factory initializer at 0xF794 requests a nonpersistent type 1 profile with literal `APN` and PDN 2. Its presence would not prove which adapter owns it.
- On a miss the driver calls 0x1F0AC at 0x24414 or 0x24488. Varying the simulated byte at +0x8842 moved the type 1 target. The encoded request carried APN `ims`, PDN 0 and enabled 1. The peer ID check at 0x24568 occurs later. A failing Windows connect call cannot be treated as a rollback.
- With both matches the replay models retirement of the last pending request, a successful Start reply, a connected indication and valid runtime settings. The same guest adapter then reaches the NDIS link-up notification. Leaving a request pending prevents completion in the control run. This experiment models allocation, the queue, I/O and OS services. It does not prove the phone would route packets, discover a P-CSCF or register.

### Probe 0.29 design

The [read-only app](probe/src/profile_check.c) checks whether the live modem exposes the second profile family and the fields used in that branch. It only sends WDS GETs. On 1.16 and 4.19 it reads packet status, current data system and the type 1 profile list. On 1.16 it also checks the type 0 inventory and examines up to 16 type 1 settings. The [app tests](probe/tests/test_profile_check.py) check both the simulated transport and the pinned 925 client. No activation or profile changes are included.

**Decision rule.** With a single LTE row, stable IDs and complete fields, zero eligible type 1 matches means the stock request could target a fallback. Keep Windows activation disabled and investigate whether two independently owned transient profiles can be established and removed safely. A positive match only supports the selector hypothesis. It confers no ownership, and an incomplete or changing inventory cannot rule out a write. Continue to require a distinct provider connection and protection against failed or stale lookups. The proxy question remains open even if the data path works.

### Probe 0.29 on the RM-892

**The quick return is consistent with a complete run.** [0.29](https://github.com/marsCatXdu/lumia_stuff/tree/69ebd4bc71cb39aecc2edc8efa4287c29956cb27/volte/probe) waits for each reply, with no deliberate sampling interval. The [screen test](probe/tests/test_profile_check.py) reproduces the reported rows with 19 simulated WDS requests. The screenshot does not measure elapsed time or identify the actual profile indices.

| Screen | Finding |
|---|---|
| Exit 0, Link 1/2, Release 2/2 | 1.16 was disconnected, 4.19 connected. Both client releases succeeded. |
| P1-5 only 1 | 1.16 reported exactly those five 3GPP indices. |
| 3GPP2 12/12 Same 1, Read 12/12, Missing 0 | The sets of type 1 indices agreed. All 12 settings reads on 1.16 supplied APN and PDN type. The app did not read type 1 settings on 4.19. |
| ims v4 0 Off 0, APN dual 3 | No exact lowercase `ims` and IPv4 match, including disabled entries. Three settings responses had the same literal `APN` and PDN 2 pattern as the factory initializer. Ownership and the contents of the remaining profiles are unknown. |
| LTE row 0/0 | Neither system status response satisfied the narrow single-row criterion. Both were well formed under the parser. Several possible arrays can produce this output. It does not contradict LTE service. |

### Replaying more than one data system

The [extended driver test](probe/tests/test_activation.py) varies the **ordered** system status array in WDS 0x6B. The decoder accepts these synthetic responses. In the modeled activation a matching 3GPP profile exists and there is no matching 3GPP2 profile. The [RAT mask definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L757-L792) distinguish LTE (3GPP, 0x20), an unused row (0 or 0x8000) and a CDMA 1x row (3GPP2, 1).

| Synthetic ordered rows | 0.29 LTE row | Driver +0x8FF4 and +0x8F20 | First proposed request |
|---|---|---|---|
| LTE only | 1 | 1, 0x20 | Modify type 1 fallback |
| LTE then unused, or unused then LTE | 0 | 1, 0x20 | Modify type 1 fallback |
| CDMA 1x then LTE | 0 | 1, 0x20 | Modify type 1 fallback |
| LTE then CDMA 1x | 0 | 2, 0x10000 | Start using a cached type 1 selector |
| Unused only, or no rows | 0 | 0, 0 | Modify type 1 fallback |

For the tested rows the loop at 0x277B8 skips inactive rows and can overwrite the prior state with a later active row. Other radio masks, service options and adapter settings have additional branches. This test does not reconstruct the live array.

A second replay uses an LTE row, an unused row, six synthetic type 0 entries including matching P6, and twelve synthetic type 1 entries with three placeholders. The first proposed command was Modify. Adding an eligible type 1 entry with a separate PDN label at a synthetic index changed it to Start with both selected indices. The modeled success replies reached the link-up indication. No real request was queued. There is still a window for a missing, stale or failed profile read to trigger fallback. Windows activation remains disabled.

### Probe 0.30 design

**Can the modem return a separate marker on a new 3GPP2 profile and let us remove that entry?** A future real `ims` APN would be a poor ownership marker. The [test](probe/src/secondary.c) uses a disposable APN ending in `.invalid` so it can recognize the new profile even if the [PDN label](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L3600-L3613) is lost. No real IMS APN is requested. This build never asks Windows or the modem to activate a data session.

1. Require a local report, user opt-in, home LTE packet attachment, an empty call list, the 1/1/1/2 link pattern, P1 IPv4 with IM CN clear, and one stable IPv4 default cellular route with no IPv6 default. Check both profile families on 1.16 and 4.19. Require exactly P1–P5 and the same set of twelve type 1 indices. Reject active 3GPP2 rows. The new display reports total, LTE and active 3GPP2 row counts for each channel. The independent NAS check establishes the LTE prerequisite.
2. After rechecking controls, request one type 1 profile on 1.16. The request has type 1, [persistence](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L3300-L3307) 0, a per-run dummy APN at 0xA1, [IPv4](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/wireless_data_service_v01.h#L5092-L5102) 0 at 0xA2 and the distinct marker at 0xB0. The [ARM encoder test](probe/tests/test_idl.py) checks Create, Get Settings, Delete, the settings response and a two-row system reply.
3. Require a successful creation with a type 1 index outside the initial set, excluding zero and 255. Require the sole new index in both views, unchanged type 0 inventory and exact APN readback. Recheck link, route and idle controls, repeat the inventory and APN checks and only then request deletion of the new index. Label and IPv4 failures still allow cleanup of an independently identified dummy entry. Verify restoration of both index sets, primary link, route and releases.
4. The [app tests](probe/tests/test_secondary.py) exercise cancellation, the factory 925 client, partial reads, collision, changed membership, rejection, lost creation reply, marker loss and failed cleanup. The checks cannot make separate requests atomic. An interrupted run, reordered responses or failed deletion could leave a profile behind. Requested nonpersistence cannot establish actual lifetime.

**Decision rule.** A clean Exit 0 would establish the type 1 lifecycle for the dummy profile. The next work would be to validate the two-family path with a distinct Windows connection and prevent fallback writes even if a lookup fails. Exit 2 is a definite creation rejection with unchanged lists. Exit 3 means that label or IPv4 verification failed despite cleanup. An uncertain outcome is a stop condition. No result measures proxy discovery, IMS registration or voice.

### Probe 0.30 on the RM-892

**A new 3GPP2 entry retained both its IPv4 setting and independent label.** The [0.30 app](https://github.com/marsCatXdu/lumia_stuff/tree/6f5988c7c9ef661a7f189a190a87307ddb5f2410/volte/probe) reported Exit 0. Both WDS channels reported two rows, one with the LTE bit and zero active 3GPP2 rows. This explains [0.29's single-row check](#replaying-more-than-one-data-system). The screen does not identify the other row, order, preferred network, exact RAT masks or service options.

| Result | Evidence |
|---|---|
| Create OK, New 1 | The new typed index appeared as the only addition to both inventories. |
| Own 2, v4 1, Label 1 | Two reads on 1.16 matched the run-specific dummy APN, PDN type zero and independent PDN label. |
| Drop OK, Lists OK | The modem acknowledged deletion and both channels reported their starting index sets for both families. |
| P1 OK, Route OK, Release 26/26 | The primary link and route checks passed and all opened clients were released. |

The [regression](probe/tests/test_secondary.py) reconstructs these screen fields from synthetic inputs. The handset report does not establish persistence across restart, uninterrupted browsing, a working Windows IMS connection or a VoLTE call.

### Saving a cellular connection in Windows

**A normal Windows Add can reach persistent storage.** The [offline tests](probe/tests/test_cm_save.py) run three separate stock ARM images with invented input and modeled Windows services. Addresses below are RVAs in the pinned RM-892 files.

1. The provisioning component `CfgSPCellular.dll` at 0x3590 initializes a type 0 context for a synthetic name. A modeled missing record leads to 0x3720. The test fills the staging APN with `ims`. The routine at 0x37DC builds a 0x418-byte record with an outer version of 4, the cellular provider GUID at +0x104, a 0x2C0-byte version 2 block at +0x158 and the APN at +0x164. The provider converter in `CmCspWwan.dll` produces the same 0x4E4-byte body as the earlier synthetic IPv4 case. No live connection ID, adapter assignment or IMS-specific binding follows from this conversion.
2. The save routine queries the name again. Missing at save time leads to `CmAddConnectionConfig`. A successful lookup on the second check leads to `CmUpdateConnectionConfig` instead. The provisioning routine cannot guarantee create-only behavior. Both calls terminate at memory-only test doubles.
3. The CM client in `CmNet.dll` selects RPC method 4 for Add. The matching dispatch entry in `CmService.dll` reaches 0x1A02C, which passes mode 1 to 0x13B10. The test then separately exercises the post-admission branch at 0x13FC8 with that mode and the full record. It observes a registry key deletion attempt for the synthetic name and the record entering the storage routine at 0x61A0. Registry handles and lookup results are simulated. The harness stops before storage. It does not demonstrate authorization or successful persistence on hardware.

This rules out treating a successful stock Add as process-local. A future live design must address the connection's lifetime, unique routing, recovery after interruption and the modem fallback behavior below. The app includes no Windows Add, Update, Delete or Acquire operation.

### Probe 0.31 design

**Can both Windows profile searches see a distinct temporary IPv4 `ims` match at the same time?** The [paired test](probe/src/paired.c) uses the type 0 settings of 0.28 and the independent type 1 label of 0.30. Both requests use the same APN and ask for nonpersistence. Using 3GPP2 as a second profile namespace follows the stock driver's LTE search behavior. There is no CDMA connection request.

- Require consent, a local report, home LTE, no calls, the expected four-link pattern and a stable ordinary P1 IPv4 route. Require the 0.30 row counts on 1.16 and 4.19. Check P1 through P5 and twelve type 1 indices on both channels. Read both families in both views. Abort before Create on incomplete fields, an existing `ims` APN regardless of case or a matching run label.
- Create A on 1.16, check it on both channels, then recheck conditions before requesting B. Require the original sets plus exactly the assigned new index per family. Numeric indices can overlap across technologies. Check the exact lowercase APN, separate labels, IPv4, no explicit disable or persistence indication and the P-CSCF via PCO and IM CN request flags on A. Each read is a separate snapshot.
- Attempt cleanup in reverse order. For each family require the original set plus its own fresh index on both channels, stable service checks and fresh APN and label comparisons on both channels. An identity conflict blocks deletion for that family. Losing B's reply does not authorize guessing B. A can still be independently verified and removed. No mutation is retried.
- Check both original index sets, client release, P1 and route. Stop if cleanup or service is uncertain. The phone could ignore nonpersistence or another client could change state between reads. The checks do not provide a transaction or compare original profile contents byte for byte.

**Evidence in the VM.** The [paired tests](probe/tests/test_paired.py) run the ARM app against synthetic replies with both a simulated client and the stock QMI client, and check both raw Create requests against the [stock encoder](probe/tests/test_idl.py). A separate test passes the synthetic inventories captured while both entries exist, the provisioner's cellular block and a modeled LTE plus inactive row through the WWAN converter and pinned miniport. With both reads successful the first proposed operation was Start with both assigned indices. Modeled success inputs led to a link-up indication. Failing just the selected A or B read changed the first proposal to Modify the corresponding cached fallback. No command went to hardware.

**Decision rule.** A clean pair would establish the staging prerequisite. It would still leave the stock fallback branch reachable on a read failure. Continue offline with a data path that can stop on lookup failure, validate a Windows interface distinct from P1 and independently establish a proxy discovery method. This test does not attempt IMS registration or establish voice support.

### Probe 0.31 on the RM-892

**Both temporary IPv4 `ims` profiles coexisted.** The [0.31 app](https://github.com/marsCatXdu/lumia_stuff/tree/b17c09162c4264d431f1fd0106623c0442b5a855/volte/probe) reported Exit 0. The [paired regression](probe/tests/test_paired.py) reproduces the result with invented indices and contents.

| Handset result | What passed |
|---|---|
| Gate OK, Read 17/17 | Each channel passed the original five type 0 and twelve type 1 profile checks. |
| 3GPP OK, 3GPP2 OK | Both creations returned success. The two indices belong to separate namespaces. |
| 1.16 and 4.19 both A/B OK/OK | Both channels could verify both labeled IPv4 profiles while the pair existed. |
| Drop B OK, A OK, Lists OK | Both deletion requests succeeded and the final profile index sets matched the starting sets on both channels. |
| P1 OK, Route OK, Release 36/36 | Ordinary data and default route checks passed. All opened QMI clients reported release success. |

This verifies the modem side of staging. The test never requested a data session. It cannot establish that Windows would select the pair, that the original profile contents were byte-identical or that browsing continued uninterrupted.

### Where the fallback indices come from

The [adapter replay](probe/tests/test_adapter_slots.py) follows the initialization sequence in the pinned RM-892 `qcmbb8960.sys`. The code at RVAs 0xF728 and 0xF794 calls 0x25260 twice. Each WDS Create (0x27) is intercepted, encoded with the stock library and completed with a synthetic response through the driver decoder. The requests contain the literal placeholder `APN`.

| Profile family | Request fields | Cached index relative to adapter |
|---|---|---|
| 3GPP | Type 0, PDP 3, TLV 0x8F = 0 | +0x8841 |
| 3GPP2 | Type 1, PDN 2, TLV 0xA8 = 3, TLV 0x8F = 0 | +0x8842 |

Both requests ask for nonpersistence. The returned index goes through +0x883E, which ends at 255. We retained the two cached values for the [activation replay](probe/tests/test_activation.py) and varied the assigned indices. With LTE and an inactive row, a failed profile lookup for one family made the first proposed Modify (0x28) follow that family's startup allocation. When the second allocation failed with Q3 and the second lookup missed, the proposed index was 255. The harness stops at the request boundary. There is no evidence that a modem accepts this sentinel.

The normal replay targets a driver-created placeholder. We cannot verify ownership or freshness of a cached index on the phone from these traces. The [Windows save path](#saving-a-cellular-connection-in-windows) can also outlive the app. No Windows configuration or activation call is included in 0.32.

### Windows cellular adapter identities

**An enumeration position cannot establish a WDS channel.** The [two-VM test](probe/tests/test_wwan_list.py) executes the factory `NDISUIO.SYS` dispatcher at 0xA134 with a synthetic device list. Its WWAN branch at 0xAE0C calls 0x4BEC for control 0x12C800. A zero-input query with a 16 KiB output buffer returns a 32-bit count, arrays of 32-bit offsets and byte lengths, and terminated UTF-16 device names of the form `\Device\{GUID}`.

A separate VM runs the factory `CmCspWwan.dll` consumer at 0x2A55C with those bytes. The count at +0x98 and 72-byte rows at +0xA0 contain the deduplicated list, with the GUID at row +0x20. The path through 0x2C848 uses `ConvertInterfaceGuidToLuid`. Permuting the input changes row order. Repeated identities merge. Device I/O, kernel synchronization, registry state, power operations and OS conversions are modeled. This test checks the serialization and parsing contract only. The input manifest pins the two additional [factory files](replay/inputs.json) for the driver and Winsock export checks.

### Probe 0.32 design

[0.27](#probe-027-on-the-rm-892) and [0.28](#probe-028-on-the-rm-892) saw the ordinary LTE address on Windows and no corresponding address for the second modem session. The next test asks whether the app can identify the Windows interfaces and select one locally before any further activation attempt.

1. The [WDS reader](probe/src/links.c) queries status (0x22) on four channels and runtime settings (0x2D, mask 0x19D01) on connected channels. The [local path test](probe/src/host_path.c) requires the 1/1/1/2 pattern with IPv4 profile 1 on 4.19 and successful releases. It compares that address in memory against a preferred, valid Windows unicast entry on the unique up cellular IPv4 default. Both the interface index and LUID must agree.
2. Use the [interface](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_if_row2) and [stack](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_ifstack_row) tables to look for four distinct cellular pairs. Require both rows up on the primary pair and both rows down or lower-layer-down with no active IPv4 default on the other three. Choose the corresponding layer of one idle pair. The snapshots are sequential and can race with a change in service.
3. Open a shared `WwanProt` handle with the read and write access bits required by the list control. Submit only the no-input list query and close the handle immediately. Reject malformed or repeated identities. Resolve each GUID to a LUID and cross-check the corresponding row's GUID. A complete map requires one device per pair and one match on the primary pair. If access is denied, the independently validated IP tables can still support the local socket checks.
4. On an unconnected IPv4 UDP socket, set and read back [IP_UNICAST_IF](https://learn.microsoft.com/en-us/windows/win32/winsock/ipproto-ip-socket-options) with the P1 interface index in network byte order. Separately try binding the ordinary address on port zero, even if the option failed. Verify the exact local address and assigned port with `getsockname`. Close the socket. On a fresh unbound socket try only the interface option with the spare index. Close it. No peer, send, route change or connection acquisition is involved.

The [ARM app tests](probe/tests/test_host_path.py) include the original QMI client and a list serialized by the original driver, simulated modem replies, Windows tables and Winsock calls. The app reports only counts and status. **Even a full pass would show local option acceptance only.** A failure on a down interface leaves behavior after activation open. A pass still needs a distinct Windows address after activation, independent evidence of the path to an IMS proxy and actual registration before testing voice.

### Probe 0.32 on the RM-892

**Windows can bind a UDP socket to the ordinary LTE address.** The [0.32 handset test](https://github.com/marsCatXdu/lumia_stuff/tree/c5d678b9c41e3c8e22dca13866fafcc33ddde40f/volte/probe) exited with code 2. It made no secondary connection attempt.

| Handset result | Evidence |
|---|---|
| WDS OK, P1 OK, IP tables OK | The active WDS address matched a preferred unicast address on the up Windows cellular IPv4 default by index and LUID. |
| Pairs 4, Idle 3 | The eight cellular rows formed four disjoint pairs. The three idle pairs had both layers down or lower-layer-down and no valid IPv4 default. |
| WWAN E570, N 0, Mapped 0, Live 0 | No usable WWAN inventory. The zeros are unpopulated counts. |
| UDP P1 IF E13, Spare IF E13 | Both attempts returned the same code. The app used 13 for a length or value mismatch and also passed through socket errors. |
| P1 bind OK, Close OK, Rel 4/4 | Binding to the P1 address and checking the assigned port succeeded. Cleanup and all four QMI releases passed. |

**Correction to the 0.32 interpretation.** The [Winsock documentation](https://learn.microsoft.com/en-us/windows/win32/winsock/ipproto-ip-socket-options) specifies network byte order for the setter. The old check required the getter to echo those same bytes on an unbound socket. Moreover, [setsockopt](https://learn.microsoft.com/en-us/windows/win32/api/winsock2/nf-winsock2-setsockopt) can defer TCP/IP validation until bind. In the [regression](probe/tests/test_socket_order.py) the archived 0.32 ARM app reproduced the full screen with a host-order echo, with zero, and with an unrelated value. The screenshot cannot distinguish these cases or a native error 13. No conclusion about the idle interface's ability to carry traffic follows.

### Why the WWAN query can return 570

The factory [driver replay](probe/tests/test_wwan_open.py) runs `NDISUIO.SYS` device open at RVA 0xA0B8 with a synthetic WWAN device, kernel callbacks and process tokens. The handler at 0x4990 accounts for open references under a lock. Two opens by the same modeled process succeeded. An open by a different process returned 0xC0000136 and left the reference count and owner unchanged. The stock `NTDLL.DLL` export `RtlNtStatusToDosErrorNoTeb` mapped this to [ERROR_NET_OPEN_FAILED (570)](https://learn.microsoft.com/en-us/windows/win32/debug/system-error-codes--500-999-). The access-denied control produced 5.

This is a precise match to the device error and a plausible explanation. The prior screen combined open, list and conversion failures. It did not identify the failing call or the live owner. The device handle is unnecessary for a local IP test and 0.33 omits it entirely.

### Probe 0.33 design

**Can a single already-bound UDP socket track a change from P1 to an idle interface and back?** The [app](probe/src/host_path.c) keeps the same ordinary WDS and Windows controls. It uses no private WWAN device operation, profile command, connection acquisition, peer, send or receive call. Indices, addresses and interface identities stay local.

1. Query [GetIpInterfaceTable](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/nf-netioapi-getipinterfacetable) for IPv4. Match the P1 layer and its three idle counterparts by both LUID and index. Reject duplicate or conflicting matches. Count [Connected](https://learn.microsoft.com/en-us/windows/win32/api/netioapi/ns-netioapi-mib_ipinterface_row) rows and check that only P1 is connected. Track whether the first eligible idle counterpart has its own IPv4 row. The IP tables are sequential snapshots. An incomplete extra table leaves the earlier P1 and stack evidence available for the independent socket checks.
2. On two fresh IPv4 UDP sockets request an interface index in network byte order and read it back. Bind port zero, then read the option again without changing it. The primary control requests the P1 address and verifies it with `getsockname`. The idle test uses a wildcard bind because no secondary address is available. A failed setter leaves the local bind as a separate control and suppresses that socket's post-bind reading.
3. Bind a third socket to the wildcard address with port zero first. Set and read P1, the idle candidate, then P1 again. This controls for a fixed or stale getter. For a pass each read must match its target under one consistent byte order. The first two sockets must also match after binding. A pre-bind zero or getter failure alone cannot rule out later validation. Each socket closes before the next opens.
4. Distinguish a missing interface row from a failed option. Use the [screen legend](probe/README.md#reading-the-result) to separate Winsock open, set and get errors, length, zero, byte order and a different index. The [IP Helper replay](probe/tests/test_ip_interface.py) checks the allocator calculation at 0xD9C0, row placement at 0xD9F6 and converter at 0x4DC4 in the pinned RM-892 DLL. It verifies the 168-byte stride, 8-byte header and connected flag at +156 using invented state and a simulated index lookup, then passes those rows to the ARM app with the stock QMI client and simulated Winsock.

**Decision point.** If the bound P1 / idle / P1 control works and the IPv4 row exists, local interface selection becomes a candidate for a Windows-owned secondary session. That still requires a distinct address and a reversible acquisition path. If P1 succeeds but idle fails, the next meaningful comparison requires an interface brought up by Windows. If P1 itself cannot be selected, investigate source-address binding as the control. None of the outcomes maps an idle interface to a modem channel, establishes packet delivery, discovers an IMS proxy or proves voice support.

### Probe 0.33 on the RM-892

**Windows retained the selected interface before and after binding.** The [0.33 handset build](https://github.com/marsCatXdu/lumia_stuff/tree/3675c586d6c3ed9ea4da1381f7837182cc786faf/volte/probe) returned Exit 0. The host-order case in the [ARM regression](probe/tests/test_socket_order.py) reproduces the screen with synthetic tables.

| Observed | Interpretation |
|---|---|
| WDS OK, P1 OK, IP OK, Pairs 4/3 | The ordinary LTE address matched. Three of four cellular stacks were idle. |
| v4 OK, Map/up 4/1, I1 | Four IPv4 rows mapped. One was connected. The selected spare had a row. |
| P1 H OK H, Idle H OK H | Both binds succeeded. Setting the index in network byte order gave a host-order readback before and after bind on this build. |
| Bind first OK, P1/I/P1 H/H/H | A wildcard-bound socket tracked both transitions on readback. |
| Close OK, Rel 4/4 | Local close and client release checks passed. |

The getter format explains how 0.32 could report E13 twice despite functional setters. The wildcard bind gave no evidence of an assigned secondary address or the actual route of a packet. The next experiment requests the address from Windows.

### Probe 0.34 design

**One Windows-managed activation with a local bind to the resulting address.** Earlier direct WDS requests brought up a modem IPv4 session without a matching Windows address. The [new path](probe/src/managed.c) uses the phone's CmNet client. The five on-demand request wrappers (open, start, query state, cancel and close) inspected in the SG 925 factory `connectivityhelper.dll` share a routine at RVA 0x8E70 returning 5. This is a static observation on SHA-256 `7316c9532723ae3af03a3ace229ad6a80dc0ceb80dc5bcd9489c7696c10d3156`, outside the replay input manifest. It says nothing about whether CmNet will grant the request.

1. Require foreground opt-in and a local report. Check home LTE, no active call, WDS links 16–19 in states 1/1/1/2, P1 on 4.19 and an IPv4 address matching the original Windows default. Require the [0.31 inventory](#probe-031-on-the-rm-892) on both WDS views. Read all 17 entries in each view and the four Windows cellular provider lists. Stop on an existing `ims` APN, a prior Windows test prefix, name conflict or missing evidence.
2. [Stage the two labeled profiles](probe/src/paired.c) and verify both on both channels. The requests ask for nonpersistence. Add a new Windows cellular record named `LQ34-` plus eight hexadecimal digits, corresponding to `LA34-` and `LB34-` on the modem. The record uses IPv4, APN `ims`, no credentials and no OEM slot override. Never call Update or change selection policy.
3. Verify the new record and retain the readback in memory. Search for the exact cellular name using the OEM session criteria, then a fresh session with empty criteria if needed. Inspect at most 32 candidates per pass. Recheck the modem pair, radio state, handle identity and full saved configuration. Only that handle can reach the single `CmAcquireConnection` call. The 15-second timeout covers the pending Windows wait. Other calls and cleanup take additional time.
4. After acceptance, inspect all four links up to four times one second apart. Require one new active link with the exact APN, staged 3GPP index and distinct IPv4 address. P1 must retain its address and default route. [Match the secondary address](probe/src/iptable.c) to a preferred unicast row on an up nondefault cellular interface. Bind an ephemeral UDP socket to that address, confirm the exact local endpoint and close. There is no peer or application traffic. Record proxy counts without values.
5. Release a successful acquisition and close the session. Delete the Windows entry only after a successful add, clean session teardown and unchanged readback. Check for absence. After an acquisition attempt check the original link pattern up to twelve times. Never force a disconnect. Require idle conditions, the expected index sets, exact labels and APN on both channels before deleting each modem entry in reverse order. Check the lists, ordinary data, route and client releases.

**Residual risk.** Windows can persist a configuration, keep a link active or [modify a cached fallback](#where-the-fallback-indices-come-from). A lost reply, interruption, name reuse or simultaneous change can defeat cleanup. The APIs do not make verification and deletion atomic. A matching final index set says nothing about changes within existing entries. A failed ownership or release check can leave test entries in place. Stop on Exit 4 or a missing final result.

**Validation boundary.** The [ARM test](probe/tests/test_managed.py) passes the app's proposed configuration through the factory WWAN converter and uses both staged inventories with the factory miniport. With simulated LTE and modem responses the 0x418-byte record matches the factory initializer and the proposed Start selects both returned profile indices. [Client tests](probe/tests/test_cm_save.py) check add and delete RPC argument layouts and trace the pending wait. No real Windows service or carrier has accepted this request in these tests.

**Decision after the run.** Exit 0 with a positive proxy count supplies a candidate for IMS registration work. With zero proxy counts the missing piece is proxy discovery. A denied request or missing Windows address leaves the host path unresolved. None of these results proves registration, voice service or audio.

### Probe 0.34 on the RM-892

**Windows denied the configuration add before any acquisition.** The [0.34 handset build](https://github.com/marsCatXdu/lumia_stuff/tree/a5f29c136d33aa6843e930e8f27dad46ea8ff98b/volte/probe) returned Exit 2. The [factory message table](probe/tests/test_mapping.py) maps 13029 to `CMRE_ACCESS_DENIED`. The [ARM regression](probe/tests/test_managed.py) reconstructs every line with a simulated denial.

| Screen | Interpretation |
|---|---|
| Gate select, CM OK, Pair OK/OK | Both modem entries were staged and verified. Windows inventory reads succeeded. |
| Add E13029, Own -, Find - N0, Up - | The configuration write was denied. The app never searched for an eligible handle or asked Windows to connect. This result cannot be attributed to the carrier. |
| Rel -/-, Del -/OK | There was no connection to release. The probe skipped deletion and confirmed the proposed Windows name was absent. |
| Drop OK/OK, Lists OK, P1 OK, Rt OK, Q36/36 | Both test entries were removed. Original index sets, primary and default route checks passed. All 36 clients reported a successful release. |

No independent browsing or continuity result was supplied. This ends the Windows profile creation experiment. The result does not establish which particular permission is missing or whether the stock Phone app can place a call.

### Probe 0.35 design

**One ordinary outgoing call, placed by the user in Phone.** The [stock driver comparison](#outgoing-voice-from-windows-to-qmi) found that the tested 925 request builder left service selection to the modem. The [idle test](#probe-015-on-the-rm-892) demonstrated a working VOICE query. Neither observed a real call. A baseline dial can answer which call mode the device actually reports, even without a working IMS registration query.

The [observer](probe/src/call_watch.c) uses a single VOICE v2 client on 1.16. It makes empty Get All Call Info requests (0x2F) and takes any All Call Status indications (0x2E) delivered to that client. No event registration change is requested. No dial, hangup, network acquisition or profile operation is included. The stock Phone app remains responsible for call control.

| VOICE field | 0x2F response | 0x2E indication |
|---|---|---|
| Counted list of 7-byte call records | 0x10, optional | 0x01, required |
| Counted call ID and 16-bit end reason pairs | 0x18 | 0x14 |

The [wire definitions](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.c) and [enums](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.h) supply the field names. [Tests with the stock 925 decoder](probe/tests/test_call_watch.py) confirm both layouts, including a reason above 255. The callback skips numbers and names and stores only bounded status fields. Raw replies are cleared. No call ID is reported.

- Select one outgoing conventional or IP voice call. Reject overlapping calls, changed IDs, conference calls, conflicting reasons and mixed observations. Match the reason by ID only within a disconnecting or ended record. A missing reason stays unknown. Its numeric domain is VOICE, separate from Windows and WDS errors.
- Require conversation state 3, IP voice type 2, outgoing direction 1 and LTE mode 4 **in one record** for the positive result. Type 0 in conversation on mode 2 or 3 identifies ordinary voice over GSM or UMTS. The best displayed state prioritizes conversation, then alerting, setup and other states. A setup indication on LTE followed by conventional voice on UMTS fails the VoLTE check.
- Sleep 500 ms between queries. Stop on Results, a short wait after a terminal record, repeated errors or a nominal 45-second deadline. The [UI handoff test](probe/tests/test_call_handoff.py) switches emulator stacks between polls. A simulated dialog dismissal or Wait leaves the timer running. A real suspension or delayed modem reply can leave a gap or extend elapsed time. The experiment makes no background execution guarantee.

**Interpretation.** A conversation on LTE is evidence about that call, independent of the data icon. Audio in each direction needs a human check. A terminal reason can identify the failure stage when captured. No outgoing record leaves both modem behavior and network disposition unknown. The app makes no claim to have enabled VoLTE.

### Probe 0.35 on the RM-892

**The stock Phone app reached origination. The second handset never rang.** The user ended the attempt after roughly ten seconds. The [0.35 observer](https://github.com/marsCatXdu/lumia_stuff/tree/fe7eca335b15f869b336dadc043ee8287ed991ca/volte/probe) returned Exit 3. The [ARM regression](probe/tests/test_call_watch.py) recreates the screen using one possible synthetic timeline.

| Observed | Interpretation |
|---|---|
| First OK, Lists 8/8, Events 3, Bad 0, Miss 0 | All eight reads returned explicit lists. Three valid status events were delivered. Neither count shows complete coverage. |
| Setup 1, Alert 0, Talk 0, End 1 | Outgoing setup and a terminal record were seen. No alerting or conversation record was captured. |
| State/T/M 1/0/0, IP+LTE 0, G/U talk 0 | The highest-ranked record shows origination, ordinary voice and no confirmed radio mode. Neither an IP voice conversation on LTE nor a GSM/UMTS conversation was observed. |
| Why 145 | [Normal call clearing](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.VoiceCallEndReason.html), consistent with the user ending the attempt. It does not explain the failure to ring. |
| ms 34500, Gap 31422, Rel 0 | The maximum interval between polls consumed roughly 91% of the observation. The modem client released successfully. |

The [state](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.VoiceCallState.html), [type](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.VoiceCallType.html) and [mode](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.VoiceCallMode.html) describe the selected call record. Mode zero alone cannot establish loss of LTE data or a circuit-switched fallback attempt. The gap is compatible with suspension. The event sequence and its timing cannot be reconstructed from this screen.

### Probe 0.36 design

**Change the service request and keep the observation in the foreground.** The [driver replay](#outgoing-voice-from-windows-to-qmi) found a difference between the legacy 925 request and the 1520 IMS example. Both use ordinary outgoing voice type 0. The 1520 example also specifies LTE service and TX/RX audio. [0.36](probe/src/lte_trial.c) tests those per-call fields with one manual confirmation. It never calls Windows profile APIs, changes modem settings, configures an APN or sends a SIP registration. This experiment changes both the caller and the request, so a different outcome cannot isolate the effect of one field.

1. The [phone UI](probe/src/trial_ui.h) requests one phone field using the system [contact picker](https://learn.microsoft.com/en-us/uwp/api/windows.applicationmodel.contacts.contactpicker.pickcontactasync). It checks a single Singapore mobile number, excludes the 99 prefix and all supplementary dial strings, and displays the normalized destination in a separate confirmation. The syntax check follows a narrow subset of the [IMDA plan](https://www.imda.gov.sg/-/media/imda/files/regulation-licensing-and-consultations/frameworks-and-policies/numbering/national-numbering-plan-and-allocation-process/imda-national-numbering-planissue12aug-2019-online.pdf). The user must verify ownership. Both dialogs default to Cancel. No call is requested unless the exact Call command is returned and an End dialog is pending.
2. Require home LTE service in Singapore, an explicit empty VOICE list, no conflicting call indication and a fresh confirmation. Submit one LTE service request. No retry or application fallback. The modem and carrier still control admission and service selection. An immediate failure reason is independent of the later release reason.
3. [Observe](probe/src/call_reader.h) the same outgoing call records as in 0.35. Poll while in the foreground with a 250 ms sleep between queries. A successful dial response alone cannot show ringing, connected speech or IMS registration. A positive classification needs conversation, IP voice and LTE in one record.
4. End or the 15-second timer requests termination only for the returned ID after a fresh single outgoing call match. Reject a conflicting ID, mixed calls, a terminal record or an excessive polling gap. Issue at most one End and check for three consecutive empty lists. Call identity checks and End are separate operations. A suspended process cannot guarantee a deadline, a lost reply can leave no trustworthy ID and releasing a client does not clear a voice call. Both phones must be within reach.

[ARM tests](probe/tests/test_lte_trial.py) run the UI and worker with artificial contacts and simulated radio replies. They include both factory encoders and decoders, the 925 QCCI and QMUX components with intercepted device access, manual End between reads, timer expiry, stale confirmation, cancellation, no service, changed identity, lost replies and an uncleared call. No handset, working audio path or carrier acceptance is implied.

### Probe 0.37 design

**The destination can be international.** The Singapore mobile restriction in [0.36](#probe-036-design) came from the test app. It supplied `+65` and used a fixed eleven-byte dial string. No handset result established that the modem needed either restriction. The serving-network check is independent and still requires non-roaming LTE on MCC 525.

The [picker and request builder](probe/src/lte_trial.c) accept one number with 7 to 15 digits and an optional leading `+`. The seven-digit floor is an app choice to exclude short codes. The ceiling follows [ITU-T E.164](https://www.itu.int/rec/T-REC-E.164/en). For international destinations use the complete international number with a leading `+` and a nonzero first digit. Bare digits remain as entered, including a single leading zero. The parser strips common formatting, rejects a leading `00`, an ambiguous `(0)`, extensions and dial commands, and does not check allocation, ownership, tariffs or carrier routing.

The confirmation displays the complete string passed to VOICE. Its first TLV counts bytes including any plus sign and excludes the terminator. The voice type, LTE service and bidirectional audio fields follow immediately, without padding. The [same one-call and End controls](#probe-036-design) still apply. There is no retry or fallback request by the app. A rejection on an international route alone cannot establish whether IMS is available.

The [ARM tests](probe/tests/test_destinations.py) use synthetic contacts. They compare the displayed destination with the outgoing bytes, exercise both factory codecs and the 925 client with intercepted transport, and check cancellation, invalid input, single submission, manual End and timer expiry. These checks cannot establish carrier acceptance or audio.

### Probe 0.37 on the RM-892

**The app closed after contact selection, before the confirmation dialog.** There is no exception record. A cancellation, an empty result or a failure to present the next dialog can also look like an abrupt exit. The [0.37 implementation](https://github.com/marsCatXdu/lumia_stuff/tree/adf5402036c1f6797d5c43033f2978b6678a13a4/volte/probe/src) only starts its worker after confirmation and presentation of End. The serving-network check is downstream of that point. This run gives no evidence of a rejected dial or IMS failure.

### Probe 0.38 design

The [keypad](probe/src/pad.c) lets the user enter an ordinary number on the Lumia. No app switch, contact, clipboard or number file is needed. The [touch handler](probe/src/pad_input.h) maps the window to a portrait 384 by 640 layout. A matching press and release activate a key. An extra digit disables review until the user deletes and checks the number. **review** clears the keypad and presents the exact dial string in a separate dialog with Cancel as default. The [People path](probe/src/trial_ui.h) is optional. It waits for a visible window before presenting another dialog and reports a missing result. If graphics setup fails, the user can opt into People.

The build uses the RM-892 WinRT metadata for the pointer event ABI and the build toolchain's Windows headers for [CoreWindow presentation](https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_2/nf-dxgi1_2-idxgifactory2-createswapchainforcorewindow) and [Direct2D](https://learn.microsoft.com/en-us/windows/win32/api/d2d1_1/nf-d2d1_1-d2d1createdevicecontext). The three graphics entry points were checked in the factory image. No firmware binaries are distributed.

The [worker](probe/src/lte_trial.c) requires registered LTE with packet service attached, a fresh confirmation, an open End control and an idle VOICE service. The country check is removed. The confirmation warns about roaming and international charges on every call. The optional [NAS roaming indicator](https://chromium.googlesource.com/chromiumos/third_party/libqmi/+/refs/heads/master/src/libqmi-glib/qmi-enums-nas.h) is displayed as R1 for roaming, R0 for home or R? for unknown. A missing indicator does not block the attempt. No carrier identity is required. The [single request and call identity checks](#probe-036-design) still apply. Roaming voice service, IMS registration and two-way audio remain unverified.

The [0.38 tests](probe/tests/test_roaming.py) run the ARM UI with synthetic taps, intercepted draw calls and simulated network replies. They check the separate confirmation, loss of visibility, picker return, home and roaming operation, idle and freshness checks, single submission and hang-up. The 925 client runs against a simulated transport. Graphics drivers and the live People app still require hardware testing.

### Probe 0.38 on the RM-892

The keypad worked. The user saw the stock calling screen and the attempt ended on its own. The receiving handset did not ring. No probe result was visible. The [0.38 worker](https://github.com/marsCatXdu/lumia_stuff/blob/0388b86d2e46784d13735073bc36a4051368e4a7/volte/probe/src/lte_trial.c) could issue End after about 15 seconds or following dismissal of the End dialog. Modem or network clearing was also possible. Seeing the stock UI alone cannot establish the selected call type, alerting, IMS registration, or who cleared the call. No reason code was reported.

Opening the retained 0.38 report in 0.39 later recovered `Dial accepted`, `Requested 1`, `Exit 3`, `Idle 1` and `Check 0`. This confirms modem acknowledgement and no observed IP voice conversation on LTE. The 0.38 file lacks the stop source, timing and end reason. The timer result below belongs only to the new 0.39 call.

### Probe 0.39 design

**Read the last report first.** The [reader](probe/src/history.c) checks this package's LocalState for matching probe filenames and version headers, skips directories and reparse points, and selects the most recent readable 0.38 or 0.39 report by file write time. It examines at most 4,096 directory matches. It accepts only bounded numeric fields from completed lines. No file text can become a dial string, a command or consent. [Last test](probe/src/saved_ui.h) opens before the keypad or modem client. Close is the default and Back action.

The 0.38 log normally contains the request flag, response class, explicit idle observation, uncertainty flag and exit code. The worker writes these only after observation. It does not retain the two reasons, raw error, timing or type and mode fields. The header alone cannot show whether dialing occurred. A missing file can reflect a different folder, an interruption or lost app data. A partial file can survive without a final result. A retained older report need not describe the latest physical attempt.

**One optional change to the call request.** The [1520 example](#outgoing-voice-from-windows-to-qmi) used automatic voice type 0, LTE service 6 and audio flags 3. Probe 0.39 changes only the type byte to [IP voice, 2](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/voice_service_v02.h#L605-L616). Both factory codecs preserved the new request. This shows the host can encode it. The 925 modem may reject it, ignore it, or lack an IMS voice path. There is no IMS provisioning, bearer setup or automatic second attempt.

The [worker](probe/src/lte_trial.c) checks local logging before dialing. It flushes a preparation marker, checks the idle indications and consent again, and flushes the reply class, optional numeric rejection and latency as they become available. The first matching outgoing observation is provisional. The final summary replaces it. All writes run outside the indication callback. An interruption between submission and the first saved response leaves uncertainty. A timer or UI stop label means the app requested End. The UI can close without a deliberate tap. Hidden is set only if the running app saw loss of visibility. A suspended app may miss the transition. The client does not send an End request using an old saved identifier.

[ARM recovery tests](probe/tests/test_call_record.py) use the preserved 0.38 executable to generate synthetic logs, feed them into 0.39, exercise a covered result window, reopen interrupted reports and verify that opening or closing a report cannot submit a call. Further tests check the explicit IP request using both factory codecs and the 925 client with intercepted transport. No hardware outcome is implied.

### Probe 0.39 on the RM-892

**The probe requested End at its 15-second limit.** The modem accepted the explicit IP voice request in 31 ms. The observation lasted 15,922 ms including cleanup. The longest interval between poll starts was 296 ms, down from 31,422 ms in [the stock dial test](#probe-035-on-the-rm-892). Neither run captured alerting or conversation.

| Retained result | What it establishes |
|---|---|
| Dial accepted, first Why ? | The modem acknowledged the request. No immediate reason was saved. This gives no SIP or network response. |
| Setup 1, Alert 0, State/T/M 1/0/0 | The selected record shows origination, ordinary voice and unknown mode. The mode cannot establish circuit-switched fallback. |
| IP+LTE 0, Talk 0 | No qualifying record combined IP voice and LTE. No conversation was observed on any mode. |
| End 1, Why 145, Stop timer | The [worker](probe/src/lte_trial.c) sent End for the tracked call. [Normal call clearing](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.VoiceCallEndReason.html) is consistent with that request. It cannot tell us whether setup would have progressed with more time. |
| Idle 1, Check 0, Exit 3 | Three successive empty lists confirmed idle. The probe reported no cleanup conflict and no confirmed IP voice conversation on LTE. |

The [summary](probe/src/call_reader.h) keeps the first of equally ranked setup records. In an [offline ARM replay](probe/tests/test_call_record.py), starting at `1/0/0` and remaining there, changing to `1/2/0`, or changing to `1/0/4` produced identical screens. A change to `1/2/4` set `IP+LTE 1` while the selected tuple stayed `1/0/0`. These are synthetic examples consistent with the timing totals. The actual sequence is unavailable.

**Decision.** Pause dialing until the 925 shows IMS registration and voice service. The 0.39 preflight checks LTE packet attachment. It neither starts an IMS session nor checks registration. Earlier [NAS readings](#rm-892-handset-results) reported voice domain 3 (3GPP), distinct from 1 (IMS). The [temporary IPv4 session](#probe-027-on-the-rm-892) supplied no IPv4 proxy and Windows had no matching address on an eligible interface. Those observations predate this call.

For a modem implementation, look for a successful IMSA registration response and full cellular voice service. [Q3 on both reads](#probe-023-on-the-rm-892) leaves both unknown. The [925 Windows status handler](#what-windows-receives) reports only SMS even in the successful replay. A host implementation would first need a usable IMS interface and proxy, then a successful SIP registration and confirmation of voice service. See [GSMA IR.92 sections 2.2.1, 4.3 and 4.4](https://www.gsma.com/newsroom/wp-content/uploads/IR.92-v11.0.pdf).

### Probe 0.40 design

**The 925 has a registration control even though it rejects the later VoLTE voice switch.** The [Windows driver tests](probe/tests/test_dm.py) showed that item 25 is outside the 925 handler's range. Item 7 is in range. We executed the SET path for both Boolean values in each of the pinned RM-892 and RM-937 radio libraries. Both handlers produced a 264-byte IMS registration manager request with just one optional field. Their own QCCI codecs independently gave the same wire bytes.

| Operation | Service / message in hex | Input or returned field |
|---|---|---|
| Read test mode | IMS settings 12 / 26 | Empty request. Successful response TLV 13, one byte |
| Request registration | IMS settings 12 / 21 | `12 01 00 00` turns test mode off |
| Restore a known 1 | IMS settings 12 / 21 | `12 01 00 01` turns test mode back on |
| Read registration | IMS application 21 / 20 | Boolean 10, optional numeric failure 11, optional extended state 12 |
| Read voice service | IMS application 21 / 21 | Voice status 11 and access network 14 |

The [Qualcomm settings definition](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L446-L473) associates turning test mode off with initiating registration. It gives no assurance that this firmware implements the backend. The [legacy registration reply](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_application_v01.h#L128-L155) supplies a Boolean and possible failure code. The 1520 codec also preserves the [extended state](https://distributions.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.ImsaImsRegistrationStatus.html). A response with a failed QMI result cannot supply positive registration or voice evidence.

**Check and confirmation.** The [worker](probe/src/ims_registration.c) reads status from QMUX 1.16, NAS LTE service and the VOICE call list. It requires packet-attached LTE, an explicitly empty call list, stable test mode and a fresh foreground confirmation. A seven-byte manager Q3 triggers the [Windows item 7 fallback](probe/src/ims_mode.c). Windows has its own client but ultimately issues the same IMS GET. It might fail too. Registration is offered only with a known 1 and no positive evidence of existing IMS service. If the value remains unknown, the app stops. A second worker repeats the checks before submitting any change on the same manager handle as its last direct read.

**Interruption and recovery.** The app creates and flushes a local marker before submitting one request. It never replays a prior approval. A missing reply cannot be retried from that installation. Acknowledgement is marked separately. A subsequent Check can offer a separate manual Restore with an acknowledged change from 1 and a confirmed current 0. The app records no SIM identity and cannot detect a swap. Keeping the original SIM and app data is important. The procedure cannot guarantee recovery after lost replies, interrupted storage or a later external change.

**Evidence.** After an explicit rejection there is one immediate observation. Otherwise the worker samples registration and voice up to twelve times with two-second sleeps, stopping early on two consecutive registered cellular voice samples or a communication problem. A restore can stop at an unregistered Boolean. No second SET is sent. The last sample, earlier positive flags and latest nonzero registration error are separate. An acknowledged SET, an LTE support flag or an APN address alone cannot establish registration.

The [ARM tests](probe/tests/test_ims_registration.py) intercept all I/O. They cover confirmation, loss of visibility, changed preconditions, malformed replies, a transient registration, a Windows-only read, local persistence, transport timeouts, explicit rejection and manual restoration. They also execute the original 925 client with virtual QMUX and check the 1520 registration and service response layouts. The device result follows below.

### Probe 0.40 on the RM-892

**The registration command was never sent.** The [0.40 worker](https://github.com/marsCatXdu/lumia_stuff/blob/9041d85542b86c32e6f3288db19f77239311c619/volte/probe/src/ims_registration.c) stopped at the original-value check. The [screen replay](probe/tests/test_ims_registration.py) recreates all nine lines with simulated replies through both the test client and the factory 925 client. These are compatible fixtures. The phone did not supply a packet capture.

| Evidence | Interpretation |
|---|---|
| Test Q3/F | Direct registration manager GET returned a result-only internal error. Windows item 7 returned phone failure. The original test-mode value remains unknown. Both reads ultimately use the same IMS settings request. |
| IMSA Q3/Q3 | Neither registration nor voice service status was available. There is no SIP result to interpret. |
| Domain 3 IMS 1 | The [3GPP voice domain](https://www.freedesktop.org/software/libqmi/libqmi-glib/latest/enum.NasLteVoiceDomain.html) and the separate IMS voice support flag match 0.2. Neither establishes registration. |
| LTE OK, Calls OK, R0 | Attached on LTE with an empty call list. The NAS roaming indication alone does not establish billing conditions. |
| No set, Rel 5/5, Exit 1 | All five direct clients released. The run left no attempt record. |

The original 925 decoder and Windows item 7 handler map both a Q3 reply and a successful GET missing the optional mode field to `0x81000001` (F). A Q3 with an extra zero mode byte also returns F. A synthetic invalid-command result returns `0x81000005` instead. The Windows result alone cannot identify which modem reply it received. No safe restore value can be inferred from F.

**What can be restored?** Both drivers can express either Boolean value. Their 16-byte decoded SET response contains the standard result and an optional settings result. The [response definition](https://github.com/os-vector/wire-os/blob/f849be949e16467fcd2b0fe9dafb7915c3d885d2/qmi/services_ext/ip_multimedia_subsystem_settings_v01.h#L475-L494) provides no original-value field. Reading 0 after setting 0 could mean either that the original was already 0 or that it changed from 1. Sending 1 would be a new decision to inhibit IMS registration. No test has established whether reboot restores this particular 925 setting.

### Probe 0.41 design

**Can the 925 accept the registration command even though both ways of reading the original setting failed?** The earlier result establishes a failure to read. Only a separate, explicitly confirmed request can test whether the modem accepts this command. This is an experiment on an idle spare phone. There is no on-device result yet.

The [0.41 worker](probe/src/ims_registration.c) keeps the original checks for a known value. The only new action is **Try once**. It requires a fresh local record, attached LTE, an explicitly empty call list and all of the following on both sides of the [warning dialog](probe/src/ims_ui.h).

| Read | Required in both checks |
|---|---|
| IMS settings 0x26 | Result-only Q3, exactly seven bytes |
| Windows item 7 | Typed phone failure 0x81000001 |
| IMSA 0x20 and 0x21 | Two result-only Q3 replies |
| NAS 0x4D | 3GPP voice domain 3, IMS voice support 1 |

Timeouts, other errors and partial replies do not qualify. The roaming indicator is displayed independently and does not remove the warning. Cancel is the default. After **Try once**, the confirmation must remain fresh and the app must stay visible during the second check. Switching between the known and unknown modes cancels the request. The request uses the existing IMS 0x21 with the single field 0x12 set to 0. It does not change APNs, set a voice preference, place calls or send texts.

The app flushes an exclusive attempt record before submitting the request. The 0.40 filenames and format are preserved. The unknown prior value is recorded as 0xFF. With or without an acknowledgement, this record blocks retries and cannot authorize Restore. Deleting app data defeats this protection and does not undo a change. Neither a later reading of 0 nor a modem acknowledgement identifies the original value.

The [ARM tests](probe/tests/test_ims_registration.py) compare the 0.40 and 0.41 screens using consistent simulated replies. The stock 925 client with a simulated modem sends only reads on 0.40. On 0.41 it emits a single settings request after confirmation. Other tests cover cancellation, invalid replies, status changes, a lost response and reopening after the attempt. They separately exercise a modem rejection, acknowledgement with unknown status, registration alone and registration with cellular voice. None predicts the modem's response.

**Decision after the test.** If the SET itself returns Q3, stop repeating this command. This would be an internal modem error without evidence of a carrier rejection. After an acknowledgement, look for a successful registration report and a separate cellular voice result. If status stays unknown, keep the record and use only read-only checks. No call test until there is evidence of registration and voice service.

### Independent cross-check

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

The SYSTEM hive selected `WMRil.dll` in all twelve samples. The scan checked 32-bit service objects, their counts, sorted message IDs and table pointers. This identifies compiled definitions. A definition does not establish that a driver calls it or the modem implements it. The original descriptor experiment modeled memory and C runtime operations. Later callback and driver tests also model the OS operations described above. It did not boot Windows, run the entire IMS service, emulate the modem or contact a carrier.
