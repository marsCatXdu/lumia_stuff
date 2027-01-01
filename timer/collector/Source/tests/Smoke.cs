using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Security.Cryptography.X509Certificates;

namespace PocketInboxUpdater
{
// Usage: test program, temporary public relay.txt, sample project ARM DLL, output directory.
internal static class Smoke
{
    static void Require(bool ok, string reason)
    {
        if (!ok)
            throw new Exception(reason);
    }
    static void Fails(Action run)
    {
        try
        {
            run();
        }
        catch (InvalidDataException)
        {
            return;
        }
        catch (IOException)
        {
            return;
        }
        throw new Exception("Unexpected success");
    }
    static byte[] Bytes(ZipArchive zip, string name)
    {
        using (var ms = new MemoryStream())
        {
            using (var entry = zip.GetEntry(name).Open()) entry.CopyTo(ms);
            return ms.ToArray();
        }
    }
    static int Main(string[] argv)
    {
        var profile = Profile.Load(argv[0]);
        byte[] arm = File.ReadAllBytes(argv[1]);
        string temp = Path.Combine(argv[2], Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temp);
        var pkg = Package.Included();
        var bytes = pkg.Prepare(profile);
        Require(Package.Digest(Kit.Check()) ==
                    "B1BC290C08D53178CF741245AD5B9516B721AEC78A8693C906D2AB970DA90246",
                "Check package wrong");
        var phone = Kit.Export(temp, profile, bytes);
        Require(Directory.GetFiles(phone).Length == 2, "Unexpected phone file");
        Require(File.ReadAllBytes(Path.Combine(phone, Kit.Root)).SequenceEqual(profile.Certificate),
                "Root mismatch");
        string app = Path.Combine(phone, Package.IncludedName);
        var back = Package.Load(app);
        Require(back.Version.ToString() == "0.3.17.0", "Wrong version");
        Require(back.Embedded.Host == profile.Host && back.Embedded.Fingerprint == profile.Fingerprint,
                "Profile mismatch");
        Require(back.Original.SequenceEqual(bytes), "Export incorrect");
        File.WriteAllText(Path.Combine(temp, "unrelated.txt"), "DO_NOT_INCLUDE");
        File.Copy(argv[0], Path.Combine(temp, "relay.txt"));
        string labels;
        Fails(() => Kit.Collect(temp, out labels));
        foreach (var name in Kit.Names)
            File.WriteAllBytes(Path.Combine(temp, name), arm);
        var collected = Kit.Collect(temp, out labels);
        using (var zip = new ZipArchive(new MemoryStream(collected), ZipArchiveMode.Read))
        {
            Require(zip.Entries.Count == 4, "Extra or missing files in ZIP");
            foreach (var name in Kit.Names)
            {
                Require(Bytes(zip, name).SequenceEqual(arm), "Archived data changed");
                Require(File.ReadAllBytes(Path.Combine(temp, name)).SequenceEqual(arm), "Source changed");
            }
            string report = Encoding.UTF8.GetString(Bytes(zip, "report.txt"));
            Require(report.Contains(Package.Digest(arm)) && report.Contains("unmatched"), "Missing checksum");
            Require(!report.Contains(temp) && !report.Contains(profile.Host) &&
                        !report.Contains("DO_NOT_INCLUDE"),
                    "Unexpected data in report");
        }
        var dest = Path.Combine(temp, Kit.Archive);
        Kit.WriteNew(dest, collected);
        Fails(() => Kit.WriteNew(dest, new byte[1]));
        Require(File.ReadAllBytes(dest).SequenceEqual(collected), "Overwritten archive");
        Fails(() => Kit.WriteNew(Path.Combine(temp, "Windows", "System32", "archive.zip"), collected));
        File.Delete(Path.Combine(temp, "PSMSRV.dll"));
        var partial = Kit.Collect(temp, out labels);
        Require(labels.Contains("PSM missing"), "Optional file not flagged");
        using (var zip = new ZipArchive(new MemoryStream(partial), ZipArchiveMode.Read))
            Require(zip.Entries.Count == 3, "Partial ZIP failed");
        var invalid = (byte[])arm.Clone();
        int pe = BitConverter.ToInt32(arm, 60);
        invalid[pe + 4] = 0x64;
        invalid[pe + 5] = 0x86;
        File.WriteAllBytes(Path.Combine(temp, Kit.Anchor), invalid);
        Fails(() => Kit.Collect(temp, out labels));
        File.WriteAllBytes(Path.Combine(temp, Kit.Anchor), new byte[3]);
        Fails(() => Kit.Collect(temp, out labels));
        Fails(() => Profile.Load(Path.Combine(temp, "unrelated.txt")));
        if (argv.Length >= 4)
        {
            foreach (var payload in new[] { Kit.Check(), bytes })
            {
                var res = Deploy.Run(argv[3], "de", false, payload, true);
                Require(res.Success && res.Log.Contains(Package.Digest(payload)),
                        "USB argument or staged file mismatch " + res.Log);
            }
        }
        Console.WriteLine("PASS profile, 0.3.17, export, collector, read-only, invalid inputs, no overwrite");
        Console.WriteLine(app);
        return 0;
    }
}
}
