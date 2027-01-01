using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Net;
using System.Security.Cryptography;
using System.Security.Cryptography.X509Certificates;
using System.Text;
using System.Text.RegularExpressions;
using System.Xml;
using System.Xml.Linq;

namespace PocketInboxUpdater
{
    internal sealed class Profile
    {
        internal readonly string Address;
        internal readonly int Port;
        internal readonly byte[] Certificate;
        internal readonly string Fingerprint;
        internal string Host { get { return Address + ":" + Port; } }

        internal Profile(string address, int port, byte[] der)
        {
            IPAddress ip;
            if (!IPAddress.TryParse(address, out ip) || ip.AddressFamily != System.Net.Sockets.AddressFamily.InterNetwork ||
                ip.ToString() != address || port < 1024 || port > 65535 || port == 8008)
                throw new InvalidDataException("Invalid relay address. Select your original relay.txt.");
            if (der.Length < 128 || der.Length > 16384 || X509Certificate2.GetCertContentType(der) != X509ContentType.Cert)
                throw new InvalidDataException("The relay root is not a public certificate.");
            var cert = new X509Certificate2(der);
            try {
                var constraints = cert.Extensions.OfType<X509BasicConstraintsExtension>().FirstOrDefault();
                if (!cert.RawData.SequenceEqual(der) || constraints == null || !constraints.CertificateAuthority)
                    throw new InvalidDataException("Expected the Pocket Bridge root certificate.");
                if (DateTime.Now < cert.NotBefore || DateTime.Now > cert.NotAfter)
                    throw new InvalidDataException("The root is outside its validity period. Check the PC clock.");
            } finally { cert.Reset(); }
            Address = address;
            Port = port;
            Certificate = der;
            Fingerprint = Package.Digest(der);
        }

        internal static Profile Load(string path)
        {
            if (new FileInfo(path).Length > 32768)
                throw new InvalidDataException("Choose the small public relay.txt created by Pocket Bridge.");
            string[] lines = File.ReadAllLines(path).Select(s => s.Trim()).Where(s => s.Length > 0).ToArray();
            int port;
            if (lines.Length != 4 || lines[0] != "PB1" || !Int32.TryParse(lines[2], out port))
                throw new InvalidDataException("Use the original ready folder's relay.txt.");
            return new Profile(lines[1], port, Convert.FromBase64String(lines[3]));
        }
    }

    internal sealed class Package
    {
        internal string Source, Hash;
        internal const string IncludedName = "PocketInbox-Recovery.appx";
        const string IncludedHash = "D09A4A875058D494252C8CCF85E6088F34ACB38EE28A11C4D1E4AC0EE28F64A6";
        internal Version Version;
        internal Profile Embedded;
        internal byte[] Original;
        readonly Dictionary<string, byte[]> files = new Dictionary<string, byte[]>(StringComparer.Ordinal);
        readonly List<string> order = new List<string>();
        const int MaxBytes = 32 * 1024 * 1024;
        const string BlockName = "AppxBlockMap.xml", TypeName = "[Content_Types].xml", Manifest = "AppxManifest.xml";
        const string RootName = "RelayRoot.cer";
        const string BlankEndpoint = "unconfigured";
        const string HashAlgorithm = "http://www.w3.org/2001/04/xmlenc#sha256";
        static readonly UTF8Encoding Utf8 = new UTF8Encoding(false, true);
        static readonly XNamespace M = "http://schemas.microsoft.com/appx/2010/manifest";
        static readonly XNamespace P = "http://schemas.microsoft.com/appx/2014/phone/manifest";
        static readonly XNamespace B = "http://schemas.microsoft.com/appx/2010/blockmap";

        internal static string Digest(byte[] data)
        {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(data)).Replace("-", "");
        }

        static XDocument ReadXml(byte[] data)
        {
            var settings = new XmlReaderSettings {
                DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null, MaxCharactersInDocument = 1500000
            };
            using (var bytes = new MemoryStream(data, false))
            using (var reader = XmlReader.Create(bytes, settings))
                return XDocument.Load(reader, LoadOptions.None);
        }

        static void Need(bool success, string reason)
        {
            if (!success) throw new InvalidDataException(reason);
        }

        internal static Package Load(string path)
        {
            Need(String.Equals(Path.GetExtension(path), ".appx", StringComparison.OrdinalIgnoreCase),
                "Choose a Pocket Inbox .appx file.");
            string full = Path.GetFullPath(path);
            using (var f = File.OpenRead(full)) return ReadPackage(f, full);
        }

        internal static Package Included()
        {
            using (var f = typeof(Package).Assembly.GetManifestResourceStream(IncludedName)) {
                Need(f != null, "The bundled APPX is missing. Select a Pocket Inbox APPX with Browse.");
                return ReadPackage(f, null);
            }
        }

        static Package ReadPackage(Stream f, string path)
        {
            var package = new Package { Source = path };
            using (var reader = new BinaryReader(f)) {
                Need(f.Length > 0 && f.Length <= MaxBytes, "Unexpected package size. Choose a Pocket Inbox build.");
                package.Original = reader.ReadBytes((int)f.Length);
            }
            package.Hash = Digest(package.Original);
            Need(path != null || package.Hash == IncludedHash, "The bundled APPX is damaged. Download the updater again.");
            package.Inspect();
            return package;
        }

        void Inspect()
        {
            long total = 0;
            var unique = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            using (var zip = new ZipArchive(new MemoryStream(Original, false), ZipArchiveMode.Read)) {
                Need(zip.Entries.Count < 512, "Too many files in this package.");
                foreach (var entry in zip.Entries) {
                    string n = entry.FullName.Replace('\\', '/');
                    // Use the .NET Framework overloads explicitly, also when compiling with Mono.
                    Need(unique.Add(n) && n.Length <= 240 && n.Split(new char[] { '/' }, StringSplitOptions.None).All(part =>
                        part.Length > 0 && part != "." && part != ".." && part.IndexOf(':') < 0),
                        "Unexpected or duplicated APPX entries.");
                    total += entry.Length;
                    Need(entry.Length >= 0 && entry.Length <= MaxBytes && total <= MaxBytes, "Package contents are too large.");
                    using (Stream raw = entry.Open())
                    using (var input = new BinaryReader(raw)) {
                        byte[] content = input.ReadBytes((int)entry.Length);
                        Need(content.Length == entry.Length && raw.ReadByte() == -1, "Incomplete APPX entry.");
                        files.Add(n, content);
                        order.Add(n);
                    }
                }
            }
            foreach (string name in new [] { Manifest, BlockName, TypeName, "endpoint.txt", "PocketInbox.exe", "Sync.dll" })
                Need(files.ContainsKey(name), "Missing " + name + ". Choose a complete Pocket Inbox package.");
            XElement manifest = ReadXml(files[Manifest]).Root;
            XElement id = manifest.Element(M+"Identity");
            XElement phone = manifest.Element(P+"PhoneIdentity");
            Need(manifest.Name == M+"Package" && id != null && phone != null &&
                (string)id.Attribute("Name") == "PocketBridge.LumiaInbox" &&
                (string)id.Attribute("Publisher") == "CN=PocketBridge" &&
                (string)id.Attribute("ProcessorArchitecture") == "arm" &&
                String.Equals((string)phone.Attribute("PhoneProductId"), "97a29cc7-e525-4d98-a86a-0e801d3882c3",
                    StringComparison.OrdinalIgnoreCase), "This is not the ARM Pocket Inbox app for Windows Phone 8.1.");
            Need(System.Version.TryParse((string)id.Attribute("Version"), out Version) && Version.Revision >= 0,
                "Missing or invalid package version.");
            var application = manifest.Element(M+"Applications").Elements(M+"Application").Single();
            Need((string)application.Attribute("Executable") == "PocketInbox.exe" &&
                (string)application.Attribute("EntryPoint") == "PocketInbox.App" &&
                manifest.Descendants(M+"ActivatableClass").Any(e => (string)e.Attribute("ActivatableClassId") == "PocketInbox.Sync"),
                "Choose a native Pocket Inbox package with the sync task.");
            VerifyBlockMap();
            string endpoint = Utf8.GetString(files["endpoint.txt"]).Trim();
            if (files.ContainsKey(RootName)) {
                Need(manifest.Descendants(M+"Certificate").Any(e => (string)e.Attribute("StoreName") == "Root" &&
                    (string)e.Attribute("Content") == RootName), "The APPX does not declare its root certificate.");
                var match = Regex.Match(endpoint, @"^([0-9.]{7,15}):([0-9]{1,5})$");
                Need(match.Success, "Unrecognized relay settings inside the package.");
                Embedded = new Profile(match.Groups[1].Value, Int32.Parse(match.Groups[2].Value), files[RootName]);
            } else {
                Need(!files.ContainsKey("AppxSignature.p7x") && !files.ContainsKey("AppxMetadata/CodeIntegrity.cat") &&
                    !manifest.Descendants(M+"Certificates").Any() && endpoint.Equals(BlankEndpoint, StringComparison.Ordinal),
                    "Choose a personalized APPX or an unsigned Pocket Inbox template.");
            }
        }

        static bool IsPayload(string name)
        {
            return name != BlockName && name != TypeName && name != "AppxSignature.p7x" && name != "AppxMetadata/CodeIntegrity.cat";
        }

        static IEnumerable<string> Blocks(byte[] data)
        {
            using (var sha = SHA256.Create())
                for (int offset = 0; offset < data.Length; offset += 65536)
                    yield return Convert.ToBase64String(sha.ComputeHash(data, offset, Math.Min(65536, data.Length - offset)));
        }

        void VerifyBlockMap()
        {
            XElement map = ReadXml(files[BlockName]).Root;
            Need(map.Name == B+"BlockMap" && (string)map.Attribute("HashMethod") == HashAlgorithm,
                "The APPX block map is invalid.");
            var remaining = new HashSet<string>(order.Where(IsPayload), StringComparer.Ordinal);
            foreach (var row in map.Elements(B+"File")) {
                string n = ((string)row.Attribute("Name") ?? "").Replace('\\', '/');
                Need(remaining.Remove(n) && (long?)row.Attribute("Size") == files[n].Length &&
                    row.Elements(B+"Block").Select(b => (string)b.Attribute("Hash")).SequenceEqual(Blocks(files[n])),
                    "Package integrity check failed. Download a clean copy of the update.");
            }
            Need(remaining.Count == 0, "The package block map is incomplete.");
        }

        internal byte[] Prepare(Profile settings)
        {
            if (Embedded != null) {
                Need(settings == null || (settings.Fingerprint == Embedded.Fingerprint && settings.Host == Embedded.Host),
                    "Package and relay.txt do not match. Choose the matching build or profile.");
                return Original;
            }
            Need(settings != null, "Select your original relay.txt to configure this build.");
            var output = new Dictionary<string, byte[]>(files);
            var names = order.Where(IsPayload).ToList();
            int firstAsset = names.FindIndex(n => n.StartsWith("Assets/", StringComparison.Ordinal));
            names.Insert(firstAsset < 0 ? names.Count : firstAsset, RootName);
            output[RootName] = settings.Certificate;
            output["endpoint.txt"] = Utf8.GetBytes(settings.Host + "\n");

            // Attach the private relay trust root to the existing package extensions.
            string xml = Utf8.GetString(files[Manifest]).Replace("\r\n", "\n");
            const string marker = "  </Extensions>\n  <Capabilities>";
            Need(xml.IndexOf(marker, StringComparison.Ordinal) >= 0 &&
                ReadXml(files[Manifest]).Root.Elements(M+"Extensions").Count() == 1,
                "Unknown manifest template. Choose the personalized APPX instead.");
            const string declaration = "    <Extension Category=\"windows.certificates\">\n" +
                "      <Certificates>\n        <Certificate StoreName=\"Root\" Content=\"RelayRoot.cer\"/>\n" +
                "        <TrustFlags ExclusiveTrust=\"true\"/>\n      </Certificates>\n    </Extension>\n";
            output[Manifest] = Utf8.GetBytes(xml.Replace(marker, declaration + marker));
            string types = Utf8.GetString(files[TypeName]);
            int idx = types.IndexOf("<Override ", StringComparison.Ordinal);
            Need(idx >= 0 && !types.Contains("Extension=\"cer\""), "Unsupported APPX content types.");
            output[TypeName] = Utf8.GetBytes(types.Insert(idx, "<Default Extension=\"cer\" ContentType=\"application/pkix-cert\" />"));
            // Store every payload without compression. LFH has a 30-byte prefix and no extra field.
            const string preamble = "<?xml version='1.0' encoding='utf-8'?>\n";
            var bmap = new StringBuilder(preamble + "<BlockMap xmlns=\"" + B.NamespaceName +
                "\" HashMethod=\"" + HashAlgorithm + "\">");
            foreach (string n in names) {
                Need(Regex.IsMatch(n, @"^[A-Za-z0-9_./ -]+$"), "Unexpected template file name.");
                byte[] data = output[n];
                bmap.Append("<File Name=\"").Append(n.Replace('/', '\\')).Append("\" Size=\"").Append(data.Length)
                    .Append("\" LfhSize=\"").Append(30 + Utf8.GetByteCount(n)).Append("\">");
                foreach (string digest in Blocks(data)) bmap.Append("<Block Hash=\"").Append(digest).Append("\" />");
                bmap.Append("</File>");
            }
            output[BlockName] = Utf8.GetBytes(bmap.Append("</BlockMap>").ToString());
            names.Add(BlockName);
            names.Add(TypeName);
            var result = new Package { Original = StoredZip.Write(names, output) };
            result.Inspect();
            Need(result.Embedded != null && result.Embedded.Host == settings.Host &&
                result.Embedded.Fingerprint == settings.Fingerprint && result.Version == Version, "Rebuilt package failed verification.");
            return result.Original;
        }
    }

    // ZIP method 0, no data descriptors or extra fields. Framework ZipArchive can
    // emit deflated streams even for NoCompression, which changes APPX block metadata.
    internal static class StoredZip
    {
        static uint Crc(byte[] data)
        {
            uint value = 0xffffffff;
            foreach (byte b in data) {
                value ^= b;
                for (int i = 0; i < 8; i++)
                    value = (value >> 1) ^ ((value & 1) != 0 ? 0xedb88320U : 0U);
            }
            return ~value;
        }
        static void Fields(BinaryWriter w, params int[] values)
        {
            foreach (int i in values) w.Write((ushort)i);
        }
        internal static byte[] Write(List<string> names, Dictionary<string,byte[]> files)
        {
            using (var ms = new MemoryStream())
            using (var central = new MemoryStream())
            using (var w = new BinaryWriter(ms))
            using (var c = new BinaryWriter(central)) {
                foreach (string n in names) {
                    byte[] name = Encoding.ASCII.GetBytes(n), data = files[n];
                    int start = (int)ms.Position;
                    uint crc = Crc(data);
                    w.Write(0x04034b50);
                    c.Write(0x02014b50);
                    Fields(c, 20);
                    foreach (var writer in new[] {w,c}) {
                        Fields(writer, 20, 0, 0, 0, (46 << 9) + 33);
                        writer.Write(crc);
                        writer.Write(data.Length);
                        writer.Write(data.Length);
                        Fields(writer, name.Length, 0);
                    }
                    Fields(c,0,0,0);
                    c.Write(32);
                    c.Write(start);
                    c.Write(name);
                    w.Write(name);
                    w.Write(data);
                }
                int offset = (int)ms.Position;
                w.Write(central.ToArray());
                w.Write(0x06054b50);
                Fields(w,0,0,names.Count,names.Count);
                w.Write((int)central.Length);
                w.Write(offset);
                Fields(w,0);
                return ms.ToArray();
            }
        }
    }
}
