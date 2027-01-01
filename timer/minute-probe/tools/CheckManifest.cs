// Host only. Load the Windows Phone SDK schema including its local imports.
using System;
using System.Xml;
using System.Xml.Schema;

public class CheckManifest
{
    public static void Main(string[] args)
    {
        var s = new XmlReaderSettings { ValidationType = ValidationType.Schema };
        s.Schemas.XmlResolver = new XmlUrlResolver();
        s.Schemas.Add("http://schemas.microsoft.com/windowsphone/2012/deployment", args[0]);
        s.Schemas.Compile();
        s.ValidationFlags |= XmlSchemaValidationFlags.ReportValidationWarnings;
        s.ValidationEventHandler += delegate(object obj, ValidationEventArgs e)
        {
            throw new Exception(e.Message);
        };
        using (var r = XmlReader.Create(args[1], s)) { while (r.Read()) {} }
        Console.WriteLine("WMAppManifest.xml passes the SDK 8.0 schema.");
    }
}
