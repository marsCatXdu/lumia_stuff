// This helper runs on the build host, never on the handset.
using System;
using System.Collections;
using System.IO;
using System.Resources;

public class PackXaml
{
    public static void Main(string[] args)
    {
        using (var output = new ResourceWriter(args[0]))
        {
            for (int i = 1; i < args.Length; i++)
                output.AddResource(Path.GetFileName(args[i]).ToLowerInvariant(),
                    new MemoryStream(File.ReadAllBytes(args[i])), true);
            output.Generate();
        }
        int count = 0;
        using (var resources = new ResourceReader(args[0]))
        {
            foreach (DictionaryEntry entry in resources)
            {
                var stream = entry.Value as Stream;
                if (stream == null || stream.Length < 10)
                    throw new Exception("Invalid XAML stream " + entry.Key);
                count++;
            }
        }
        if (count != args.Length - 1) throw new Exception("Missing XAML stream");
    }
}
