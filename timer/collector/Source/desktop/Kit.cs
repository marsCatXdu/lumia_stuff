using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;

namespace PocketInboxUpdater
{
internal static class Kit
{
    internal const string CheckName = "LumiaTimerCheck.appx";
    internal const string Anchor = "TimeBrokerServer.dll";
    internal const string Archive = "Lumia1020-Timers.zip";
    internal const string Root = "LumiaRoot.cer";
    internal static readonly string[] Names = { "Windows.ApplicationModel.Background.TimeBroker.dll", Anchor,
                                                "PSMSRV.dll" };

    // SHA-256 of the archived 925 samples. The phone's short CRC labels are hints only.
    static readonly Dictionary<string, string> Known =
        new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase) {
            { "8214f6ef6abf47895ac3503d53bd1a821598fc65d195a78846b75dc50a5a4af3", "925 trigger backup" },
            { "0829b9d58d44fcefb64b65a22adb68bf3fe501d39c7ee827db83a6787647c31f", "925 trigger v1" },
            { "e5666b2041db2e15211755a9c9e65f648c2f237e076a3efbf5910192babe3a1b", "925 trigger live" },
            { "13d49f5cfbf55b9a9535de905927622fe957eb09e5a44ee887944149defc3cca", "925 broker backup" },
            { "ddb8348ad65ffa31a9cc5ea792b5ddb12d84c24f07639381678606709d6600fb", "925 broker v1" },
            { "b440d876f3ce5a0839eda1d98198ef98767d364436b6a3df1da7752fafe48364", "925 broker wake" },
            { "48d76d585e980073762180bf5a720c160f7cff8ad2a0883f1e734c6e54e209ba", "925 broker live" },
            { "f68755ea7773764a8f05027d63579a54b091a9ccc4b4eeb7bd8c1f57d37133c3", "925 PSM snapshot" }
        };

    internal static byte[] Check()
    {
        using (Stream stream = typeof(Kit).Assembly.GetManifestResourceStream(CheckName)) using (
            var buf = new MemoryStream())
        {
            if (stream == null)
                throw new InvalidDataException("Missing Lumia Timer Check.");
            stream.CopyTo(buf);
            byte[] bytes = buf.ToArray();
            if (Package.Digest(bytes) != "B1BC290C08D53178CF741245AD5B9516B721AEC78A8693C906D2AB970DA90246")
                throw new InvalidDataException("Damaged Timer Check package.");
            return bytes;
        }
    }

    static byte[] ReadPhoneDll(string path)
    {
        var info = new FileInfo(path);
        if (!info.Exists)
            throw new FileNotFoundException("Missing " + info.Name +
                                            ". Copy the three DLLs into one folder.");
        const int limit = 8 * 1024 * 1024;
        if (info.Length < 128 || info.Length > limit || (info.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException("Unexpected size or link for " + info.Name);
        byte[] bytes;
        using (var reader =
                   new BinaryReader(new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read)))
        {
            bytes = reader.ReadBytes(limit + 1);
        }
        if (bytes.Length != info.Length)
            throw new InvalidDataException("File changed while reading " + info.Name);
        int pe = BitConverter.ToInt32(bytes, 0x3c);
        if (bytes[0] != 'M' || bytes[1] != 'Z' || pe < 64 || pe > bytes.Length - 26 ||
            BitConverter.ToUInt32(bytes, pe) != 0x4550 || BitConverter.ToUInt16(bytes, pe + 4) != 0x1c4 ||
            (BitConverter.ToUInt16(bytes, pe + 22) & 0x2000) == 0 ||
            BitConverter.ToUInt16(bytes, pe + 24) != 0x10b)
            throw new InvalidDataException(info.Name +
                                           " is not a Windows ARM32 DLL. Choose the Lumia files.");
        return bytes;
    }

    static void Entry(ZipArchive zip, string name, byte[] bytes)
    {
        using (var outFile = zip.CreateEntry(name, CompressionLevel.Optimal).Open())
            outFile.Write(bytes, 0, bytes.Length);
    }

    internal static byte[] Collect(string folder, out string summary)
    {
        var report = new StringBuilder("Lumia 1020  |  user-reported OS 8.10.12393.890\r\n");
        report.AppendLine("Exact SHA-256 comparison with Lumia 925 archive. No files modified.");
        var results = new List<string>();
        using (var buf = new MemoryStream())
        {
            using (var zip = new ZipArchive(buf, ZipArchiveMode.Create, true))
            {
                foreach (string name in Names)
                {
                    string path = Path.Combine(folder, name);
                    if (name == "PSMSRV.dll" && !File.Exists(path))
                    {
                        report.AppendLine(name + "  unavailable");
                        results.Add("PSM missing");
                        continue;
                    }
                    byte[] bytes = ReadPhoneDll(path);
                    string hash = Package.Digest(bytes), label;
                    if (!Known.TryGetValue(hash, out label))
                        label = "unmatched";
                    report.AppendLine().AppendLine(name).AppendLine(hash).AppendLine(bytes.Length +
                                                                                     " bytes  |  " + label);
                    results.Add(label);
                    Entry(zip, name, bytes);
                }
                Entry(zip, "report.txt", Encoding.UTF8.GetBytes(report.ToString()));
            }
            summary = String.Join("  /  ", results);
            return buf.ToArray();
        }
    }

    // The GUI saves a new archive to the PC, never alongside mounted Windows system files.
    internal static void WriteNew(string path, byte[] data)
    {
        string full = Path.GetFullPath(path);
        if (full.Replace('/', '\\').IndexOf("\\Windows\\", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new IOException("Save to a PC folder outside Windows, such as your Desktop.");
        using (var f = new FileStream(full, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            f.Write(data, 0, data.Length);
    }

    internal static string Export(string parent, Profile profile, byte[] personalized)
    {
        string dir = Path.Combine(parent, "Lumia1020-" + Guid.NewGuid().ToString("N").Substring(0, 8));
        if (dir.Replace('/', '\\').IndexOf("\\Windows\\", StringComparison.OrdinalIgnoreCase) >= 0)
            throw new IOException("Choose a PC folder outside Windows.");
        Directory.CreateDirectory(dir);
        WriteNew(Path.Combine(dir, Package.IncludedName), personalized);
        WriteNew(Path.Combine(dir, Root), profile.Certificate);
        return dir;
    }
}
}
