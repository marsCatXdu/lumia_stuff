# Build verification

The supplied XAP and a second build from an empty working directory produced the same bytes on Debian 13 x86-64 with Python 3.12 and Mono 6.12.0.199. Each build used the reference assemblies and manifest schemas extracted from the English Windows Phone SDK 8.0 core CAB.

| Check | Result |
| --- | --- |
| Project rebuild | Clean build matched the packaged XAP byte for byte |
| XAP SHA-256 | `184b4de00d172c0be3ec5850ce4c9a7ab68e62420f5de5f03c9610710cc9891e` |
| Manifest and archive | SDK schema validation and archive checks passed |
| Managed assemblies | Both use Microsoft.Phone 8.0.0.0 and phone mscorlib 2.0.5.0. MainPage and App XAML streams are embedded. |
| Desktop agent harness | Passed natural local, developer local, rejected re-arm, stale task, natural HTTP, developer HTTP, mismatched echo, HTTP 503 and timeout scenarios |
| Server | Matched request IDs, accepted timing export and rejected malformed uploads and unrelated routes |
| Analysis tools | Checked simulated gaps, a silent run, copy verification, malformed input and matching versus incompatible PE metadata |
| Device | Deployment, live wake-up timing, locked Wi-Fi, battery drain and the installed scheduler change await a physical phone test |

The desktop harness invokes the agent directly. The 60-second wait is a request sent to the OS in developer mode. There is no measured phone interval in this report.
