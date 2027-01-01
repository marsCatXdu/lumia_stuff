using System;
using System.IO;

namespace PocketInboxUpdater
{
internal static class Kit
{
    internal const string CheckName = "LumiaTimerCheck.appx";
    internal const string TrialName = "LumiaTimerTrial.appx";
    internal const string Anchor = "TimeBrokerServer.dll";
    internal const string Root = "LumiaRoot.cer";
    internal static readonly string[] Names = { "Windows.ApplicationModel.Background.TimeBroker.dll",
                                                 Anchor, "PSMSRV.dll" };
    static readonly int[] Lengths = { 40960, 192512, 122880 };
    static readonly string[] Original = {
        "8214F6EF6ABF47895AC3503D53BD1A821598FC65D195A78846B75DC50A5A4AF3",
        "13D49F5CFBF55B9A9535DE905927622FE957EB09E5A44EE887944149DEFC3CCA",
        "F68755EA7773764A8F05027D63579A54B091A9CCC4B4EEB7BD8C1F57D37133C3"
    };
    static readonly string[] Modified = {
        "E5666B2041DB2E15211755A9C9E65F648C2F237E076A3EFBF5910192BABE3A1B",
        "48D76D585E980073762180BF5A720C160F7CFF8AD2A0883F1E734C6E54E209BA"
    };
    internal enum Pair { Original, Patched, Mixed, Unknown }

    internal static byte[] App(bool trial)
    {
        string name = trial ? TrialName : CheckName;
        string digest = trial ? "313B29CF7A498740AC4171692D33BDB214EE1A25829978CF92C4A129EAEE4C05"
                              : "B1BC290C08D53178CF741245AD5B9516B721AEC78A8693C906D2AB970DA90246";
        using (Stream stream = typeof(Kit).Assembly.GetManifestResourceStream(name))
        using (var buf = new MemoryStream())
        {
            if (stream == null) throw new InvalidDataException("Missing " + name);
            stream.CopyTo(buf);
            byte[] data = buf.ToArray();
            if (Package.Digest(data) != digest)
                throw new InvalidDataException("Damaged " + name);
            return data;
        }
    }

    // Read a bounded buffer only. Never load a DLL, write it or change its permissions.
    static string FileHash(string folder, int n)
    {
        string file = Path.Combine(folder, Names[n]);
        var info = new FileInfo(file);
        if (!info.Exists || (info.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new IOException("Cannot verify " + Names[n] + ". Select the full phone System32 folder.");
        if (info.Length != Lengths[n]) return "";
        using (var stream = new BinaryReader(new FileStream(file, FileMode.Open, FileAccess.Read, FileShare.Read)))
        {
            byte[] data = stream.ReadBytes(Lengths[n] + 1);
            if (data.Length != Lengths[n]) return "";
            return Package.Digest(data);
        }
    }

    internal static void CheckKit(string folder)
    {
        for (int n = 0; n < 2; ++n)
        {
            if (FileHash(Path.Combine(folder, "Restore"), n) != Original[n] ||
                FileHash(Path.Combine(folder, "Install"), n) != Modified[n])
                throw new InvalidDataException("The Install or Restore files differ. Extract a clean copy of the ZIP.");
        }
    }

    internal static Pair Verify(string folder, out string report)
    {
        int changed = 0;
        bool unknown = false;
        string[] details = new string[3];
        for (int n = 0; n < 3; ++n)
        {
            string hash = FileHash(folder, n);
            if (hash == Original[n])
                details[n] = n == 2 ? "unchanged" : "original";
            else if (n < 2 && hash == Modified[n])
            {
                ++changed;
                details[n] = "patched";
            }
            else
            {
                unknown = true;
                details[n] = "UNEXPECTED";
            }
        }
        report = "Trigger   " + details[0] + "     /     Broker   " + details[1] + "     /     PSM   " + details[2];
        return unknown ? Pair.Unknown : changed == 0 ? Pair.Original : changed == 2 ? Pair.Patched : Pair.Mixed;
    }

    internal static void WriteNew(string path, byte[] data)
    {
        string full = Path.GetFullPath(path);
        if (full.Replace('/', '\\').IndexOf(@"\Windows\", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new IOException("Choose a PC folder outside Windows.");
        using (var f = new FileStream(full, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            f.Write(data, 0, data.Length);
    }

    internal static string Export(string parent, Profile profile, byte[] personalized)
    {
        string dir = Path.Combine(parent, "Lumia1020-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        if (dir.Replace('/', '\\').IndexOf(@"\Windows\", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new IOException("Choose a PC folder outside Windows.");
        Directory.CreateDirectory(dir);
        WriteNew(Path.Combine(dir, Package.IncludedName), personalized);
        WriteNew(Path.Combine(dir, Root), profile.Certificate);
        return dir;
    }
}
}
