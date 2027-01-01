# VoLTE on the Lumia 925

*Old Phones, Old Days*, 1 January 2027

Project history for the Nokia Lumia 925 RM-892, probes 0.1 through 0.41

**The modem accepted our dial request in 31 ms. The other phone never rang.** The Lumia could browse over LTE and open a separate IPv4 session on the access point named “ims”. We never confirmed registration with the carrier’s IP Multimedia Subsystem (IMS), the service that handles voice over LTE (VoLTE).

## Why we tried

We wanted to keep a Snapdragon S4 Lumia usable for calls on LTE while retaining its original hardware and Windows Phone 8.1. A [Lumia 1520 project][lumia-1520-project] had combined Windows 10 Mobile with Xiaomi Mi 4 components. We investigated whether the same approach could work on the older 920, 925 and 1020. The hands-on tests used one 925 running OS build 8.10.12393.890.

We had a useful comparison. The owner had made a VoLTE call with the same SIM in another handset while roaming on the same network. That made a general restriction on the SIM or roaming less likely. The carrier could still treat the 925 differently.

## What the evidence established

| Question | Strongest observation on the 925 |
| --- | --- |
| Did cellular data work? | Yes. A fresh page loaded with Wi-Fi off after the prepaid SIM was topped up. |
| Could it open a second data connection? | Yes. The modem reported a distinct IPv4 address for the “ims” profile. We found no matching address on the Windows interfaces we could see. |
| Did IMS register? | Unknown. Both the registration and voice-service queries returned internal errors. |
| Did a call connect? | No conversation or alerting was observed. The receiving handset did not ring. |

## Where we stopped

**0.40 was the last reported handset run.** It stopped before changing IMS test mode. We delivered 0.41 with an optional registration request, then closed the project at the owner’s request. We have no handset result for 0.41.

This history draws on handset screens, the owner’s observations and the [project record][project-record]. We omitted phone numbers, subscriber identifiers and carrier names.

## Finding the active LTE connection

*Probes 0.1–0.23*

### Why the 1520 software could not run unchanged

We compared [twelve factory images][l1472-l1491] and ran selected ARM routines in an emulator. In the [compatibility test][l5-l29], the stock S4 client read all 37 entries in the 925’s IMS settings table. It rejected all 92 entries from the 1520 and all 94 from the Mi 4. The newer tables used a different format. A direct transplant would fail before reaching a SIM or carrier.

We built Lumia QMI Probe to compare what the modem reported through the Qualcomm MSM Interface (QMI) with what Windows exposed to an app.

### A working browser contradicted our first reading

**0.1–0.6.** The [early probes][l44-l85] showed LTE attachment and an IMS voice support flag of 1. The reported voice domain was 3 (3GPP). The modem returned Q3, an internal error, when asked for IMS registration. The [event subscriptions][l170-l187] also failed, leaving us without a status update.

At first the prepaid SIM had run out of credit. After a top-up, the owner verified [working mobile data in 0.4][l108-l122] with Wi-Fi off. The data client still said “disconnected.” We needed to find which connection that client was actually observing.

### Separating service names from working services

**0.7–0.12.** The modem [advertised both IMS services][l211-l224] at version 1.0. Windows returned the same connection candidate even for an invented name. [Profile P1][l381-l392] matched ordinary data. We found no verified IMS role for P2.

**0.13–0.16.** The [925 radio driver][l434-l464] rejected the newer VoLTE switch. The SIM exposed a ready USIM and no visible IMS-specific SIM application. We matched several [installed radio files][l533-l543] to the factory image, strengthening the link between the emulator and this phone.

**0.17–0.20.** We briefly advertised data and media services (DCM and RTP) on the phone. [No modem request appeared][l650-l661] in the observation window. 0.19 returned immediately because both subscriptions failed. 0.20 simply read the profiles. P2 through P5 all held the same placeholder.

**0.21–0.23.** The [four-channel comparison][l827-l840] resolved the browser puzzle. Channels 1.16, 2.17 and 3.18 were idle. Channel 4.19 carried P1 over IPv4. The [active and idle channels][l863-l876] returned the same IMS errors. Finding the right data channel fixed our interpretation, while registration remained unknown.

## A second connection on the modem

*Probes 0.24–0.34*

With ordinary data identified as P1, we could distinguish it from a temporary profile named P6. We set P6’s access point name (APN) to ims and asked the modem to start a separate session. The question was whether Windows could use that session for IMS signaling.

### IPv4 worked after two IPv6 failures

| Probe | Request | Handset result |
| --- | --- | --- |
| 0.24 | IPv6 | Start failed with Q14 and internal reason 2/204. The phone browsed normally before and after. |
| 0.25 | IPv6, embedded data call | Same failure in 15 ms. No network rejection cause was reported. |
| 0.26 | IPv4, embedded data call | Start succeeded in 156 ms. P6 reported the ims APN and an IPv4 address. |
| 0.27 | IPv4, dual-stack profile | Start succeeded in 250 ms. Three samples found P1’s address in Windows and no match for P6. |
| 0.28 | IPv4, IPv4-only profile | Start succeeded in 281 ms. Three more samples gave the same result. |

Each row represents a separate run. Times measure the modem’s response to the Start request. The [session logs][l906-l1071] show successful cleanup and passing checks on P1 and the default route.

### What Windows could see

In [0.27][l1006-l1018] and [0.28][l1060-l1072], we watched each connection for 4.062 seconds. Two gaps remained. Windows had no visible interface with P6’s address. The modem also returned no IPv4 address or name for the P-CSCF, the first proxy an IMS client normally contacts. The IPv6 proxy list was absent. Both registration checks still returned Q3.

**0.29–0.31.** We initially missed LTE because our check expected one data-system row. The modem returned two. We then [created and removed paired profiles][l1185-l1196], one each in the 3GPP and 3GPP2 inventories. Both channels could read them.

**0.32–0.34.** Correcting a [byte-order assumption][l1229-l1271] showed Windows could select an interface and bind a socket. Connection Manager then returned [E13029, access denied][l1290-l1301], while adding the profile. The app never reached the Windows connection request. Both temporary entries were removed.

## Call setup without ringing

*Probes 0.35–0.39*

We wanted to know whether the phone could place a call even if the status queries failed. We compared a normal call in the Windows Phone dialer with manually confirmed requests sent directly to the modem. The owner controlled the receiving handset.

### From the stock dialer to the keypad

**0.35.** The [ordinary call][l1322-l1335] reached outgoing setup. The second phone stayed silent. The owner ended the call after about ten seconds. A 31.4-second gap between polls made the trace incomplete. The observer also received three valid call events.

**0.36–0.37.** In an [offline driver comparison][l545-l569], the 925 left service selection to the modem. The 1520’s IMS example explicitly selected LTE. We built a one-call test, removed an initial Singapore-only destination restriction, then encountered an app exit after contact selection. We never captured its cause.

**0.38.** A [local keypad][l1361-l1376] removed the need to switch apps and allowed international numbers while roaming. The owner saw the standard call screen, then the attempt ended without ringing. Version 0.39 recovered the saved 0.38 report. The modem had accepted the request, but that log lacked the timing and end reason.

### 0.39 identified what ended the call

The detailed report was initially labeled 0.38. The owner confirmed it came from a fresh [0.39 attempt][l1389-l1405]. This time the request explicitly selected IP voice. The longest polling gap fell to 296 ms.

| Reported field | What it established |
| --- | --- |
| Dial accepted, 31 ms | The modem acknowledged the request. We captured no reply from the carrier’s IMS service. |
| Setup 1, Alert 0, Talk 0 | The call reached origination. No record showed ringing, conversation or IP voice over LTE. |
| Stop timer, Why 145 | The probe requested hang-up at 15 seconds. Normal clearing was consistent with that request. |
| 15,922 ms, Idle 1 | The total included cleanup. Three successive empty call lists confirmed the phone was idle. |

The timer explains how the attempt ended. It leaves the lack of ringing unexplained. We stopped dialing and turned to IMS registration.

## The final registration experiment

*Probes 0.40–0.41*

The 925 and 1520 drivers could both encode a control for IMS test mode. The [registration manager][l1407-l1427] defines 1 as blocking registration and 0 as initiating it. This older control was distinct from the newer VoLTE voice switch that the 925 driver had rejected.

### 0.40 stopped before sending a change

| Last reported screen | Interpretation |
| --- | --- |
| Gate mode unknown | The app required a known starting value before offering a change. That condition failed. |
| Test Q3/F, R0 | The direct read failed. Windows also reported failure. R0 indicated home service in that sample despite the owner’s report of roaming. |
| IMSA Q3/Q3 | The IMS application service supplied neither a registration state nor a voice-service result. |
| Domain 3, IMS 1 | The 3GPP voice domain and IMS support flag matched the early readings. Neither proves registration. |
| No set, Rel 5/5, Exit 1 | The app sent no settings change and released all five direct clients. |

### What “no verified undo” meant

The [driver replay][l1429-l1443] showed that Windows used the same error for two cases. The modem could reject the read, or it could reply without the setting. The write response would supply no copy of the old value. If the original was already 0, sending 1 to “restore” it would instead disable registration. We could not establish whether rebooting would restore the original setting.

### 0.41 was delivered without a reported handset result

With the owner’s approval, we added [Try once][l1445-l1464] behind a separate warning. It offered one request to turn off test mode if the 0.40 results repeated. The change could persist and affect calls or SMS. The app would save an attempt record and block retries. Check remained read-only. **Whether the modem would accept the request remains unknown.**

The [final source revision][final-source-revision] passed 488 offline tests across 70 modules, including [registration tests][registration-tests] with simulated replies. The [technical log][technical-log] records the individual trials.

**Archived package** `LumiaQmiProbe-0.41-WP81-ARM.zip`

[lumia-1520-project]: https://github.com/mdl0412/Lumia1520-RM937-Win10M-VoLTE/tree/a6d608d847d96923209e38cdc7dcf0b27458690e
[project-record]: https://github.com/marsCatXdu/lumia_stuff/tree/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte
[l1472-l1491]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1472-L1491
[l5-l29]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L5-L29
[l44-l85]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L44-L85
[l170-l187]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L170-L187
[l108-l122]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L108-L122
[l211-l224]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L211-L224
[l381-l392]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L381-L392
[l434-l464]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L434-L464
[l533-l543]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L533-L543
[l650-l661]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L650-L661
[l827-l840]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L827-L840
[l863-l876]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L863-L876
[l906-l1071]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L906-L1071
[l1006-l1018]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1006-L1018
[l1060-l1072]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1060-L1072
[l1185-l1196]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1185-L1196
[l1229-l1271]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1229-L1271
[l1290-l1301]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1290-L1301
[l1322-l1335]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1322-L1335
[l545-l569]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L545-L569
[l1361-l1376]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1361-L1376
[l1389-l1405]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1389-L1405
[l1407-l1427]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1407-L1427
[l1429-l1443]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1429-L1443
[l1445-l1464]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md#L1445-L1464
[final-source-revision]: https://github.com/marsCatXdu/lumia_stuff/commit/3eea524017d5f1da7a7661d643acfc97b9e3dff3
[registration-tests]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/probe/tests/test_ims_registration.py
[technical-log]: https://github.com/marsCatXdu/lumia_stuff/blob/3eea524017d5f1da7a7661d643acfc97b9e3dff3/volte/analysis.md
