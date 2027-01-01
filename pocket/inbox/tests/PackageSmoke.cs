using System;
using System.IO;
using PocketInboxUpdater;
class PackageSmoke
{
    public static void Main(string[] args)
    {
        var app=Package.Included();
        var profile=Profile.Load(args[0]);
        var data=app.Prepare(profile);
        File.WriteAllBytes(args[1],data);
        var result=Package.Load(args[1]);
        if(result.Embedded.Host!=profile.Host || result.Embedded.Fingerprint!=profile.Fingerprint ||
           result.Version!=app.Version || Package.Digest(data)!=Package.Digest(result.Prepare(null)))
            throw new Exception("Wrong profile or corrupt package.");
        Console.WriteLine("PASS  "+result.Version+" / "+result.Embedded.Host);
    }
}
