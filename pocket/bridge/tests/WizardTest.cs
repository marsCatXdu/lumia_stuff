using System;
using System.IO;
using System.Windows.Forms;
using System.Reflection;
using System.Drawing;
using System.Linq;
using System.Text;
namespace PocketInboxUpdater
{
class WizardTest
{
    static void Need(bool v)
    {
        if (!v)
            throw new Exception("assert failed");
    }
    static void Show(Wizard w, string name)
    {
        w.Refresh();
        Application.DoEvents();
        System.Threading.Thread.Sleep(160);
        Application.DoEvents();
        using (var b = new Bitmap(w.ClientSize.Width, w.ClientSize.Height))
        {
            using (var g = Graphics.FromImage(b))
            {
                g.CopyFromScreen(w.PointToScreen(Point.Empty), Point.Empty, b.Size);
            }
            b.Save(Path.Combine(Workspace.Home, name + ".png"));
        }
    }
    [STAThread]
    static void Main(string[] argv)
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Workspace.Home = Path.GetFullPath(argv[0]);
        Directory.CreateDirectory(Workspace.Home);
        var p = Workspace.Load(null, "8.8.8.8", "18443");
        Need(p.CanPair && p.Private() [1].StartsWith("a/8.8.8.8/") && p.Private() [2].StartsWith("w/8.8.8.8/") &&
             p.Created);
        Need(!Encoding.ASCII.GetString(File.ReadAllBytes(p.Vault)).Contains(p.Private()[1]));
        var p2 = Workspace.Load(Workspace.Recent, null, null);
        Need(p2.Private()[1] == p.Private()[1] && !p2.Created);
        Console.WriteLine("PASS protected pairing, reopening, no source profile changes");
        var p3 = Workspace.Load(argv[1], null, null);
        Need(!p3.CanPair && !p3.Created);
        Need(Directory.GetFiles(p3.Files).Length == 3);
        Need(!File.Exists(Path.Combine(p3.Files, "PocketBridge.apk")));
        File.Copy(Path.Combine(p3.Files, "PocketInbox-0.3.16.appx"), Path.Combine(Workspace.Home, "target.appx"),
                  true);
        Console.WriteLine("PASS old profile and private-free phone file set");
        string kit = Path.Combine(Workspace.Home, "old-profile-" + Guid.NewGuid().ToString("N") + ".tar.gz");
        try
        {
            Need(p3.ExportServer(kit) == "saved" && new FileInfo(kit).Length > 1000000);
            bool rejected = false;
            try
            {
                p.ExportServer(Path.Combine(p.Files, "test.tar.gz"));
            }
            catch (InvalidOperationException)
            {
                rejected = true;
            }
            Need(rejected);
        }
        finally
        {
            if (File.Exists(kit))
                File.Delete(kit);
        }
        Console.WriteLine("PASS Linux kit and Phone files protection");
        using (var w = new Wizard())
        {
            w.Show();
            Action<string, object> set = (n, v) =>
                typeof(Wizard).GetField(n, BindingFlags.Instance | BindingFlags.NonPublic).SetValue(w, v);
            Action<string> call = (n) =>
                typeof(Wizard).GetMethod(n, BindingFlags.Instance | BindingFlags.NonPublic).Invoke(w, null);
            set("chosen", @"C:\PocketBridge\ready\relay.txt");
            call("ProfilePage");
            Show(w, "existing");
            set("fresh", true);
            call("ProfilePage");
            Show(w, "new");
            set("current", p3);
            call("ServerPage");
            Show(w, "upgrade");
            set("current", p);
            call("ServerPage");
            Show(w, "server");
            call("SSHPage");
            Show(w, "ssh");
            set("healthy", true);
            call("PhonesPage");
            Show(w, "phones");
            w.Close();
        }
        Console.WriteLine("PASS guided screens");
    }
}
}
