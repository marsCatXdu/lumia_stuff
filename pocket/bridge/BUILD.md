# Build and verification

This directory contains the setup wizard, the native relay and test fixtures. The public build includes only the Windows Phone binary input and does not bundle an APK. Build the Android sender separately. The phone clients themselves are unchanged from Pocket Bridge 0.2 and Pocket Inbox 0.3.16. The generic APPX is intentionally missing its relay endpoint. Use the wizard to personalize it.

## Build the server and helper

Use x86-64 Linux with Bash, gzip, GCC, static libc development files and Go 1.27.5. Keep the embedded Bash script in LF format. The first build needs the modules listed in go.mod and go.sum. Run these commands from pocket/bridge.

    bash build.sh
    go vet -tags 'netgo osusergo sqlite_omit_load_extension' ./...

The script builds dist/pocketbridge as a static Linux binary and compresses it into tool/relay.gz. The Go helper embeds that resource. The two helper builds are dist/setup-test for Linux tests and desktop/BridgeWorker.exe for Windows. The script also runs the unit tests. The helper accepts base64-encoded fields through standard input. Base64 is only a transport encoding, so never record the pipe contents.

## Build the desktop app

Copy the desktop source directory including the new BridgeWorker.exe to a Windows x64 machine with .NET Framework 4.8 and run desktop\Build.cmd. This produces dist\PocketBridgeSetup-1.0-Public.exe. The shipped desktop executable was compiled with Mono against .NET Framework 4.5 reference assemblies using the same C# language version and embedded resources. Runtime resources are extracted to a unique local work directory and removed after each operation. Do not publish generated profiles, transfer kits or private keys.

## Tests

- Go tests exercise the TLS profile and database, legacy migration checks, corrupted or missing storage, SSH host key verification before authentication, password and encrypted OpenSSH key logins, transfer integrity, cleanup and the manual archive. SSH tests use a local fixture that accepts a fixed set of commands without executing them.
- Run **python3 tests/installer.py** to check the embedded installer against temporary filesystem trees. The test substitutes systemd and firewalld commands. It covers a busy port, a successful migration, backups and rollback after a failed local check.
- Run **python3 tests/interop.py** with Python 3.11+ and a full JDK. This uses the Android Java format, a legacy SQLite inbox, TLS 1.2, a mismatched root, retries, pagination, a restart and a read from the previous relay implementation. Use an isolated test computer. All requests use loopback, while the test service temporarily listens on IPv4 interfaces.
- Optionally run **python3 tests/old_setup.py /path/to/PocketBridge-0.2** with the original 0.2 source and Python cryptography installed. The test generates temporary old credentials and tests the original certificate and key against the new server.
- The optional WizardTest.cs harness uses desktop sources and resources. Build it with a console entry point of PocketInboxUpdater.WizardTest and the Linux helper embedded as BridgeWorker.exe for Mono. Pass a disposable empty directory and a public test profile from a different setup as its two arguments. Use a private graphical desktop. It generates disposable private material and screenshots. Delete the entire test directory after use.

## Validation boundary

The release was exercised on x86-64 Linux using localhost SSH/TLS, real SQLite, the legacy Python generator and Java sender, a simulated ARM client and the Mono desktop harness. The service file also passed systemd-analyze verify with the build path substituted. The test environment did not include a running Fedora systemd or SELinux host, a Windows desktop or physical phones. A real deployment still requires a verified SSH host key, the correct provider firewall rule, and a sample from the phones.
