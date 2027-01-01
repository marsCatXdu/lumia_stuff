using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Text;
using System.Security.Cryptography.X509Certificates;

namespace PocketInboxUpdater
{
// Pass a disposable relay profile, original timer ZIP, scratch folder, kit directory and optional mock SDK.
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
        Kit.CheckKit(argv[3]);
        string temp = Path.Combine(argv[2], Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temp);
        var pkg = Package.Included();
        var bytes = pkg.Prepare(profile);
        Require(Package.Digest(Kit.App(false)) ==
                    "B1BC290C08D53178CF741245AD5B9516B721AEC78A8693C906D2AB970DA90246",
                "Check package wrong");
        Require(Package.Digest(Kit.App(true)) ==
                    "313B29CF7A498740AC4171692D33BDB214EE1A25829978CF92C4A129EAEE4C05",
                "Trial package wrong");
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
        string detail;
        Fails(() => Kit.Verify(temp, out detail));
        using (var zip = new ZipArchive(File.OpenRead(argv[1]), ZipArchiveMode.Read)) {
            foreach (var name in Kit.Names)
                File.WriteAllBytes(Path.Combine(temp, name), Bytes(zip, name));
        }
        var original = Kit.Names.Select(n => File.ReadAllBytes(Path.Combine(temp, n))).ToArray();
        var patched = Kit.Names.Take(2).Select(n => File.ReadAllBytes(Path.Combine(argv[3], "Install", n))).ToArray();
        for (int i=0; i<2; ++i) {
            Require(original[i].SequenceEqual(File.ReadAllBytes(Path.Combine(argv[3], "Restore", Kit.Names[i]))),
                    "Restore differs from phone");
        }
        for (int flag=0; flag<4; ++flag) {
            for (int n=0; n<2; ++n)
                File.WriteAllBytes(Path.Combine(temp, Kit.Names[n]), (flag & (1<<n)) != 0 ? patched[n] : original[n]);
            var expected = flag==0 ? Kit.Pair.Original : flag==3 ? Kit.Pair.Patched : Kit.Pair.Mixed;
            var before = Kit.Names.Select(n => File.ReadAllBytes(Path.Combine(temp, n))).ToArray();
            Require(Kit.Verify(temp, out detail)==expected, "Wrong verdict " + detail);
            Console.WriteLine(detail);
            for (int n=0; n<3; ++n) {
                var path = Path.Combine(temp, Kit.Names[n]);
                Require(before[n].SequenceEqual(File.ReadAllBytes(path)), "Verifier modified its input");
                var broken = (byte[])before[n].Clone();
                broken[234] ^= 1;
                File.WriteAllBytes(path, broken);
                Require(Kit.Verify(temp, out detail)==Kit.Pair.Unknown, "Corrupt input");
                File.WriteAllBytes(path, new byte[0]);
                Require(Kit.Verify(temp, out detail)==Kit.Pair.Unknown, "Truncated input");
                File.Delete(path);
                Fails(() => Kit.Verify(temp, out detail));
                File.WriteAllBytes(path,before[n]);
            }
        }
        foreach (string dir in new[] {"Restore", "Install"}) {
            Directory.CreateDirectory(Path.Combine(temp,dir));
            foreach(string name in Kit.Names.Take(2))
                File.Copy(Path.Combine(argv[3],dir,name),Path.Combine(temp,dir,name));
        }
        Kit.CheckKit(temp);
        foreach (string dir in new[] {"Restore", "Install"}) {
            foreach(string name in Kit.Names.Take(2)) {
                string file=Path.Combine(temp,dir,name);
                var corrupt=File.ReadAllBytes(file);
                corrupt[427]^=1;
                File.WriteAllBytes(file,corrupt);
                Fails(() => Kit.CheckKit(temp));
                File.Copy(Path.Combine(argv[3],dir,name),file,true);
            }
        }
        File.WriteAllText(Path.Combine(temp, "unrelated.txt"), "DO_NOT_INCLUDE");
        Fails(() => Kit.WriteNew(Path.Combine(temp, "unrelated.txt"), new byte[3]));
        Fails(() => Kit.WriteNew(Path.Combine(temp, "Windows", "System32", "file"), new byte[2]));
        Fails(() => Profile.Load(Path.Combine(temp, "unrelated.txt")));
        if (argv.Length >= 5)
        {
            foreach (var payload in new[] { Kit.App(false), Kit.App(true), bytes })
            {
                var res = Deploy.Run(argv[4], "de", false, payload, true);
                Require(res.Success && res.Log.Contains(Package.Digest(payload)),
                        "USB argument or staged file mismatch " + res.Log);
            }
        }
        Console.WriteLine("PASS profile, 0.3.17, export, read-only verification, both mixed states, corrupt or missing files");
        Console.WriteLine(app);
        return 0;
    }
}
}
