using System;
using System.Diagnostics;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace PocketInboxUpdater
{
    internal static class Discovery
    {
        const string ToolFile = "AppDeployCmd.exe";
        static string PreferredToolPath {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                    "PocketBridge", "Updater", "sdk.txt"); }
        }

        internal static void RememberSdk(string tool)
        {
            if (!IsSdk(tool)) return;
            string dest = PreferredToolPath;
            Directory.CreateDirectory(Path.GetDirectoryName(dest));
            File.WriteAllText(dest, tool);
        }

        internal static bool IsSdk(string path)
        {
            return !String.IsNullOrWhiteSpace(path) && File.Exists(path) &&
                String.Equals(Path.GetFileName(path), ToolFile, StringComparison.OrdinalIgnoreCase);
        }

        internal static string FindSdk()
        {
            try {
                if (File.Exists(PreferredToolPath) && new FileInfo(PreferredToolPath).Length < 4096) {
                    string saved = File.ReadAllText(PreferredToolPath).Trim();
                    if (IsSdk(saved)) return saved;
                }
            } catch (Exception) { /* A read-only profile does not prevent normal discovery. */ }
            string[] bases = {Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                Environment.GetFolderPath(Environment.SpecialFolder.ProgramFiles),
                Environment.GetEnvironmentVariable("ProgramFiles(x86)"),
                Environment.GetEnvironmentVariable("ProgramFiles")};
            foreach (var root in bases) {
                if (String.IsNullOrEmpty(root)) continue;
                string tool = Path.Combine(root, "Microsoft SDKs", "Windows Phone", "v8.1",
                    "Tools", "AppDeploy", ToolFile);
                if (IsSdk(tool)) return tool;
            }
            // Do not auto-run a similarly named executable from a downloaded package directory.
            return null;
        }

        internal static string FindProfile(string appFolder, string packagePath)
        {
            // Prefer the user's existing config beside the updater over a file
            // accompanying a dropped download. Choose can override the selection.
            foreach (string dir in new[] {appFolder, String.IsNullOrEmpty(packagePath) ? null : Path.GetDirectoryName(packagePath)}) {
                if (String.IsNullOrEmpty(dir)) continue;
                foreach (string f in new[] {Path.Combine(dir, "relay.txt"), Path.Combine(dir, "ready", "relay.txt")}) {
                    if (File.Exists(f)) return f;
                }
            }
            return null;
        }
    }

    internal sealed class Result
    {
        internal bool Success;
        internal string Message, Log;
    }

    internal static class Deploy
    {
        const int MaxLog = 24000;

        internal static Result Run(string sdk, string target, bool launch, byte[] data, bool install)
        {
            if (!Discovery.IsSdk(sdk)) throw new FileNotFoundException("Locate the WP8.1 SDK's AppDeployCmd.exe.");
            if (target == null || !Regex.IsMatch(target, @"\A(de|[0-9]{1,5})\z"))
                throw new ArgumentException("Select USB or enter a numeric SDK device index.");
            using (var guard = new Mutex(false, @"Local\PocketBridge.Update.97a29cc7")) {
                try {
                    if (!guard.WaitOne(0)) throw new InvalidOperationException("Another Pocket Inbox update is running.");
                } catch (AbandonedMutexException) { /* This thread now owns the mutex. */ }
                try { return RunOnce(sdk, target, launch, data, install); }
                finally { guard.ReleaseMutex(); }
            }
        }

        static Result RunOnce(string sdk, string target, bool launch, byte[] data, bool install)
        {
            string folder = Path.Combine(Path.GetTempPath(), "PocketInbox-" + Guid.NewGuid().ToString("N"));
            string path = Path.Combine(folder, "PocketInbox.appx");
            Directory.CreateDirectory(folder);
            var output = new StringBuilder();
            try {
                // Only the already checked snapshot is staged, never the whole ready folder.
                using (var f = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None)) {
                    f.Write(data, 0, data.Length);
                }
                string op = install ? "/install" : (launch ? "/updatelaunch" : "/update");
                var info = new ProcessStartInfo {
                    FileName = sdk,
                    Arguments = op + " \"" + path + "\" /targetdevice:" + target,
                    WorkingDirectory = Path.GetDirectoryName(sdk),
                    UseShellExecute = false,
                    RedirectStandardOutput = true,
                    RedirectStandardError = true,
                    CreateNoWindow = true
                };
                DataReceivedEventHandler capture = delegate(object sender, DataReceivedEventArgs e) {
                    if (e.Data != null) lock (output) {
                        if (output.Length < MaxLog) output.AppendLine(e.Data.Substring(0, Math.Min(e.Data.Length, MaxLog - output.Length)));
                    }
                };
                int code;
                using (var process = new Process {StartInfo = info}) {
                    process.OutputDataReceived += capture;
                    process.ErrorDataReceived += capture;
                    process.Start();
                    process.BeginOutputReadLine();
                    process.BeginErrorReadLine();
                    process.WaitForExit(); // drain both redirected streams on the worker thread
                    code = process.ExitCode;
                }
                string text = output.ToString().Trim();
                bool ok = code == 0 && !Regex.IsMatch(text,
                    @"(?im)^\s*(?:error\s*(?:[:\-]|0x)|deployment failed\b|update failed\b|usage\s*:|invalid argument\b)");
                string msg = ok ? "Deployment complete. Open Pocket Inbox on the Lumia." : Explain(text);
                return new Result {
                    Success = ok, Message = msg,
                    Log = "AppDeployCmd.exe " + op + " PocketInbox.appx /targetdevice:" + target +
                        Environment.NewLine + "Exit code " + code + Environment.NewLine + text
                };
            } finally {
                try { File.Delete(path); Directory.Delete(folder, false); }
                catch (IOException) { }
                catch (UnauthorizedAccessException) { }
            }
        }

        static string Explain(string raw)
        {
            string text = raw.ToLowerInvariant();
            if (text.Contains("not installed") || text.Contains("not found on the device"))
                return "Pocket Inbox must already be installed on this phone.";
            if (text.Contains("connect") || text.Contains("no device") || text.Contains("locked"))
                return "Check the USB cable, unlock the phone and try again.";
            if (text.Contains("version") || text.Contains("downgrade"))
                return "Check that the selected build is newer than the installed one.";
            return "The SDK reported a problem. Open Details for the full message.";
        }
    }
}
