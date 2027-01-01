using System;
using System.IO;
using System.Linq;
using System.Text;
using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Text.RegularExpressions;

namespace PocketInboxUpdater
{
internal sealed class Workspace
{
    internal Profile Profile;
    internal string Folder, Text, Vault, Files;
    internal bool Created;
    internal bool CanPair
    {
        get {
            return File.Exists(Vault);
        }
    }
    static readonly Encoding Utf = new UTF8Encoding(false);
    internal static string Home = Path.Combine(
        Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData), "PocketBridge", "Setups");
    internal static string Recent
    {
        get {
            try
            {
                string path = Path.Combine(Home, "recent.txt");
                if (File.Exists(path))
                {
                    string s = File.ReadAllText(path);
                    if (File.Exists(s))
                        return s;
                }
            }
            catch
            {
            }
            return Discovery.FindProfile(AppDomain.CurrentDomain.BaseDirectory, null) ?? "";
        }
    }

    static byte[] Resource(string name)
    {
        using (var stream = Assembly.GetExecutingAssembly().GetManifestResourceStream(name))
        {
            if (stream == null)
                throw new InvalidDataException("Setup file incomplete. Extract the original ZIP.");
            using (var mem = new MemoryStream())
            {
                stream.CopyTo(mem);
                return mem.ToArray();
            }
        }
    }
    internal static string[] Run(params string[] items)
    {
        // Extract the embedded helper to a new private location. No app data goes
        // into this executable. Send requests and responses over anonymous pipes.
        string dir = Path.Combine(Home, ".run-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(dir);
        string exe = Path.Combine(dir, "BridgeWorker.exe");
        try
        {
            using (FileStream f = new FileStream(exe, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                byte[] raw = Resource("BridgeWorker.exe");
                f.Write(raw, 0, raw.Length);
            }
            var si = new ProcessStartInfo { FileName = exe,
                                            UseShellExecute = false,
                                            RedirectStandardInput = true,
                                            RedirectStandardOutput = true,
                                            RedirectStandardError = true,
                                            CreateNoWindow = true,
                                            WorkingDirectory = dir };
            // The Linux test harness exercises this exact pipe format under Mono.
            if (Environment.OSVersion.Platform == PlatformID.Unix)
            {
                si.FileName = "/usr/bin/chmod";
                si.Arguments = "700 \"" + exe + "\"";
                using (var t = Process.Start(si))
                {
                    t.WaitForExit();
                    if (t.ExitCode != 0)
                        throw new IOException("Test worker mode failed.");
                }
                si.FileName = exe;
                si.Arguments = "";
            }
            using (var p = Process.Start(si))
            {
                var results = p.StandardOutput.ReadToEndAsync();
                var errors = p.StandardError.ReadToEndAsync();
                foreach (string v in items)
                    p.StandardInput.WriteLine(Convert.ToBase64String(Utf.GetBytes(v ?? "")));
                p.StandardInput.Close();
                if (!p.WaitForExit(270000))
                {
                    p.Kill();
                    throw new IOException("Connection timed out. Use Check HTTPS before retrying.");
                }
                Task.WaitAll(results, errors);
                string[] lines =
                    results.Result.Split(new char[] { '\n', '\r' }, StringSplitOptions.RemoveEmptyEntries)
                        .Select(x => Utf.GetString(Convert.FromBase64String(x)))
                        .ToArray();
                if (lines.Length == 0)
                    throw new IOException(
                        "The setup helper could not finish. Check Windows security notifications and retry.");
                if (p.ExitCode != 0)
                    throw new InvalidOperationException(lines[0]);
                return lines;
            }
        }
        finally
        {
            try
            {
                File.Delete(exe);
                Directory.Delete(dir);
            }
            catch (IOException)
            {
            }
            catch (UnauthorizedAccessException)
            {
            }
        }
    }
    static void Publish(string dest, byte[] b)
    {
        if (File.Exists(dest))
        {
            if (File.ReadAllBytes(dest).SequenceEqual(b))
                return;
            throw new IOException("The existing file differs. Move it aside first.\n" + dest);
        }
        string t = dest + ".tmp-" + Guid.NewGuid().ToString("N");
        try
        {
            File.WriteAllBytes(t, b);
            File.Move(t, dest);
        }
        finally
        {
            if (File.Exists(t))
                File.Delete(t);
        }
    }
    internal static Workspace Load(string filename, string ip, string port)
    {
        Directory.CreateDirectory(Home);
        var w = new Workspace();
        string[] generated = null;
        if (String.IsNullOrEmpty(filename))
        {
            generated = Run("new", ip, port);
            if (generated.Length != 4)
                throw new IOException("Profile creation failed.");
            w.Text = generated[0];
            w.Created = true;
        }
        else
        {
            if (!File.Exists(filename))
                throw new FileNotFoundException("Choose your original relay.txt first.");
            var imported = Profile.Load(filename);
            w.Text = "PB1\n" + imported.Address + "\n" + imported.Port + "\n" +
                     Convert.ToBase64String(imported.Certificate) + "\n";
        }
        string fp = Run("validate", w.Text)[0];
        if (!Regex.IsMatch(fp, "^[A-F0-9]{64}$"))
            throw new InvalidDataException("Profile validation failed.");
        w.Folder = Path.Combine(Home, fp);
        w.Files = Path.Combine(w.Folder, "Phone files");
        w.Vault = Path.Combine(w.Folder, "Pairing.dpapi");
        Directory.CreateDirectory(w.Files);
        if (generated != null)
        {
            string secret = String.Join("\n", generated.Skip(1).ToArray());
            Publish(w.Vault, ProtectedData.Protect(Utf.GetBytes(secret), Utf.GetBytes(fp),
                                                   DataProtectionScope.CurrentUser));
        }
        string profile = Path.Combine(w.Files, "relay.txt");
        Publish(profile, Utf.GetBytes(w.Text));
        w.Profile = Profile.Load(profile);
        if (w.Profile.Fingerprint != fp)
            throw new InvalidDataException("Relay fingerprint changed.");
        File.WriteAllText(Path.Combine(Home, "recent.txt"), profile, Utf);
        Publish(Path.Combine(w.Files, "LumiaRoot.cer"), w.Profile.Certificate);
        Publish(Path.Combine(w.Files, "PocketInbox-0.3.16.appx"), Package.Included().Prepare(w.Profile));
        return w;
    }
    internal string[] Private()
    {
        if (!CanPair)
            throw new InvalidOperationException(
                "Use the original phone codes. A public profile contains no codes.");
        byte[] b = ProtectedData.Unprotect(File.ReadAllBytes(Vault), Utf.GetBytes(Profile.Fingerprint),
                                           DataProtectionScope.CurrentUser);
        try
        {
            string[] v = Utf.GetString(b).Split(new char[] { '\n' });
            if (v.Length != 3 || !v[1].StartsWith("a/") || !v[2].StartsWith("w/"))
                throw new InvalidDataException("Damaged pairing data.");
            return v;
        }
        finally
        {
            Array.Clear(b, 0, b.Length);
        }
    }
    internal string Check()
    {
        return Run("check", Text)[0];
    }
    internal string Probe(string port, string user)
    {
        return Run("probe", Text, port, user)[0];
    }
    internal string Apply(string port, string user, string pin, string password, string key, string passphrase,
                          string sudo, string zone)
    {
        string stored = CanPair ? Private()[0] : "";
        return Run("apply", Text, port, user, pin, password, key, passphrase, sudo, zone, stored)[0];
    }
    internal string ExportServer(string filename)
    {
        string full = Path.GetFullPath(filename);
        string files = Path.GetFullPath(Files) + Path.DirectorySeparatorChar;
        if (full.StartsWith(files, StringComparison.OrdinalIgnoreCase) ||
            full.StartsWith(@"\\", StringComparison.Ordinal))
            throw new InvalidOperationException("Choose a local folder outside Phone files.");
        if (!full.EndsWith(".tar.gz", StringComparison.OrdinalIgnoreCase))
            throw new InvalidOperationException("Keep the .tar.gz extension.");
        return Run("export", Text, CanPair ? Private()[0] : "", full)[0];
    }
    internal Result Lumia(bool update, string sdk)
    {
        return Deploy.Run(sdk, "de", true, Package.Included().Prepare(Profile), !update);
    }
}
}
