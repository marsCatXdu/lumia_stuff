using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;

[assembly:AssemblyTitle("Pocket Inbox Updater")]
[assembly:AssemblyProduct("Pocket Inbox Updater")]
[assembly:AssemblyDescription("In-place USB updates for Pocket Inbox on Windows Phone 8.1")]
[assembly:AssemblyVersion("1.10.0.0")]
[assembly:AssemblyFileVersion("1.10.0.0")]

namespace PocketInboxUpdater
{
    static class Program
    {
        [DllImport("user32.dll")] static extern bool SetProcessDPIAware();
        [STAThread] static void Main(string[] args)
        {
            if (Ui.IsWindows) SetProcessDPIAware();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try { Application.Run(new MainWindow(args.Length == 1 ? args[0] : null)); }
            catch (Exception ex) { MessageBox.Show(ex.Message, "Pocket Inbox Updater", MessageBoxButtons.OK, MessageBoxIcon.Error); }
        }
    }

    sealed class MainWindow : Form
    {
        readonly string home = AppDomain.CurrentDomain.BaseDirectory;
        readonly float scale;
        readonly ActionButton browse, sdkButton, settingsButton, update;
        readonly OpenCheck launch;
        readonly ToolTip tips = new ToolTip();
        readonly Timer ticker = new Timer {Interval=500};
        readonly Stopwatch elapsed = new Stopwatch();
        string appPath, sdk, profilePath, explicitProfile, target = "de", lastLog = "";
        string caption="", note="", packageProblem="", profileProblem="";
        Package app;
        Profile profile;
        byte[] snapshot;
        bool busy, finished, haveTool;
        Color statusColor = Ui.Muted;
        int D(int n) { return (int)Math.Round(n*scale); }

        internal MainWindow(string arg)
        {
            Text="Pocket Inbox · Recover previous version";
            AutoScaleMode=AutoScaleMode.None;
            FormBorderStyle=FormBorderStyle.FixedSingle;
            MaximizeBox=false; StartPosition=FormStartPosition.CenterScreen;
            BackColor=Ui.Base; ForeColor=Ui.Ink; DoubleBuffered=true;
            using (var g=CreateGraphics()) scale=Math.Max(1f,g.DpiX/96f);
            ClientSize=new Size(D(568),D(508));
            Font=Ui.Type(15*scale,false);
            try { Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath); } catch (Exception) { }
            browse=ButtonAt("Browse...",ActionButton.Style.Light,428,124,94,38,Ui.Card,ChooseApp);
            settingsButton=ButtonAt("Choose...",ActionButton.Style.Link,453,201,88,34,Ui.Base,ChooseSettings);
            sdkButton=ButtonAt("Locate...",ActionButton.Style.Link,453,250,88,34,Ui.Base,ChooseSdk);
            launch=new OpenCheck(scale) {Checked=true, BackColor=Ui.Base, Bounds=new Rectangle(D(28),D(312),D(301),D(32))};
            Controls.Add(launch);
            update=ButtonAt("Update phone",ActionButton.Style.Main,27,428,514,54,Ui.Base,SendUpdate);
            ButtonAt("Details",ActionButton.Style.Light,451,35,90,36,Ui.Base,ShowDetails);
            tips.SetToolTip(settingsButton,"Choose your original relay.txt. No pairing codes or private keys are needed.");
            tips.SetToolTip(update,"Use the SDK's update operation. No uninstall or fallback install.");
            ticker.Tick+=delegate {if(busy) {caption="Updating phone   " + elapsed.Elapsed.ToString(@"m\:ss"); Invalidate();}};
            FormClosing+=delegate(object s,FormClosingEventArgs e) {
                if (busy && e.CloseReason==CloseReason.UserClosing) {
                    e.Cancel=true; note="Wait for the deployment tool to finish before closing."; Invalidate();
                }
            };
            AllowDrop=true;
            DragEnter+=delegate(object s,DragEventArgs e) {
                e.Effect=(!busy && e.Data.GetDataPresent(DataFormats.FileDrop)) ? DragDropEffects.Copy : DragDropEffects.None;
            };
            DragDrop+=delegate(object s,DragEventArgs e) {
                var paths=e.Data.GetData(DataFormats.FileDrop) as string[];
                if(busy || paths==null) return;
                if(paths.Length!=1) { Status("Choose one file","Drop a single APPX or relay.txt.",Ui.Alert); return; }
                if (IsProfileOrFolder(paths[0])) SelectSettings(paths[0]);
                else SetApp(paths[0]);
            };
            sdk=Discovery.FindSdk();
            if(!String.IsNullOrEmpty(arg) && IsProfileOrFolder(arg)) {
                explicitProfile=ProfileFile(arg);
                arg=null;
            }
            // The bundled build is deterministic even beside the old ready folder.
            SetApp(String.IsNullOrEmpty(arg) ? null : arg);
            Activated+=delegate {
                if (!busy && !finished && profile==null && explicitProfile==null)
                    RefreshChecks();
            };
        }

        static bool IsProfileOrFolder(string path)
        {
            return path.EndsWith(".txt",StringComparison.OrdinalIgnoreCase) || Directory.Exists(path);
        }

        static string ProfileFile(string path)
        {
            if(!Directory.Exists(path)) return path;
            return Discovery.FindProfile(path,null) ?? Path.Combine(path,"relay.txt");
        }

        ActionButton ButtonAt(string text,ActionButton.Style kind,int x,int y,int w,int h,Color bg,EventHandler action)
        {
            var b=new ActionButton(text,kind,scale,bg) { Bounds=new Rectangle(D(x),D(y),D(w),D(h)) };
            b.Click+=action; Controls.Add(b); return b;
        }

        void Status(string title,string info,Color color)
        {
            caption=title;note=info;statusColor=color;
            Invalidate();
        }

        void ChooseApp(object sender,EventArgs e)
        {
            using (var dialog=new OpenFileDialog {Title="Select a newer Pocket Inbox update",Filter="Windows Phone package (*.appx)|*.appx",RestoreDirectory=true}) {
                dialog.InitialDirectory=appPath==null ? home : Path.GetDirectoryName(appPath);
                if(dialog.ShowDialog(this)==DialogResult.OK) SetApp(dialog.FileName);
            }
        }

        void SetApp(string path)
        {
            appPath=path;lastLog="";packageProblem=""; app=null;
            try {app=path==null ? Package.Included() : Package.Load(path);}
            catch(Exception ex){packageProblem=ex.Message;}
            RefreshChecks();
        }

        void ChooseSettings(object sender,EventArgs e)
        {
            try {
                using(var dialog=new OpenFileDialog {Title="Select the existing relay.txt",Filter="Relay profile (*.txt)|*.txt|All files (*.*)|*.*",RestoreDirectory=true}) {
                    dialog.InitialDirectory=profilePath!=null ? Path.GetDirectoryName(profilePath) :
                        (Directory.Exists(Path.Combine(home,"ready")) ? Path.Combine(home,"ready") : home);
                    if(dialog.ShowDialog(this)==DialogResult.OK) SelectSettings(dialog.FileName);
                }
            } catch(Exception ex) {
                lastLog=ex.Message;
                Status("Could not open the picker","Drop relay.txt or the original ready folder onto this window.",Ui.Alert);
            }
        }

        void SelectSettings(string path)
        {
            explicitProfile=ProfileFile(path);lastLog="";
            RefreshChecks();
        }

        void ChooseSdk(object sender,EventArgs e)
        {
            using(var dialog=new OpenFileDialog {Title="Locate the trusted WP8.1 SDK tool",Filter="Windows Phone deployment tool|AppDeployCmd.exe",RestoreDirectory=true}) {
                if(dialog.ShowDialog(this)!=DialogResult.OK) return;
                if(!Discovery.IsSdk(dialog.FileName)) {Status("Select AppDeployCmd.exe","Choose the command-line tool from your Windows Phone 8.1 SDK.", Ui.Alert); return;}
                sdk=dialog.FileName;
                try {Discovery.RememberSdk(sdk);} catch(Exception ex){lastLog="SDK path not saved. "+ex.Message;}
                RefreshChecks();
            }
        }

        void RefreshChecks()
        {
            finished=false;snapshot=null;profile=null;profileProblem="";profilePath=null;
            // A bad APPX must not suppress profile discovery or disable Choose.
            try {
                profilePath=explicitProfile ?? Discovery.FindProfile(home,appPath);
                if(profilePath!=null) profile=Profile.Load(profilePath);
                else if(app!=null) profile=app.Embedded;
            } catch(Exception ex){profileProblem=ex.Message;}
            string buildProblem="";
            if(app!=null && profile!=null) {
                try {snapshot=app.Prepare(profile);}
                catch(Exception ex){buildProblem=ex.Message;}
            }
            haveTool=Discovery.IsSdk(sdk);
            tips.SetToolTip(sdkButton, haveTool ? sdk : "Select the SDK's AppDeployCmd.exe.");
            tips.SetToolTip(browse, appPath ?? "Restores the 0.3.10 interface. Browse only for a different APPX.");
            tips.SetToolTip(settingsButton, profilePath ?? "Choose relay.txt, or drop the ready folder here.");
            settingsButton.Enabled=!busy;
            update.Text="Update phone"; update.Enabled=haveTool && snapshot!=null;
            if(profileProblem.Length>0) Status("Check relay settings",profileProblem,Ui.Problem);
            else if(packageProblem.Length>0) Status("Check the package",packageProblem,Ui.Problem);
            else if(buildProblem.Length>0) Status("Could not prepare the update",buildProblem,Ui.Problem);
            else if(profile==null) Status("Choose relay.txt","Drop your ready folder or relay.txt here, or click Choose.",Ui.Alert);
            else if(!haveTool) Status("Locate the WP8.1 SDK","Click Locate and choose AppDeployCmd.exe from your SDK.",Ui.Alert);
            else Status("Ready to update","Connect by USB, unlock the phone and close Pocket Inbox.",Ui.Accent);
        }

        async void SendUpdate(object sender,EventArgs e)
        {
            if(busy || finished || snapshot==null) return;
            try {
                if (!Discovery.IsSdk(sdk)) {RefreshChecks(); return;}
                if (app.Source!=null && Package.Load(app.Source).Hash!=app.Hash) {
                    SetApp(app.Source);
                    Status("The selected file changed","Review the new package before updating.",Ui.Alert);
                    return;
                }
                if(profilePath!=null) {
                    var fresh=Profile.Load(profilePath);
                    if(fresh.Host!=profile.Host || fresh.Fingerprint!=profile.Fingerprint) {
                        RefreshChecks();Status("The profile changed","Review the new relay settings before updating.",Ui.Alert);return;
                    }
                }
            } catch(Exception err) {Status("Check the selected files",err.Message,Ui.Problem);return;}
            busy=true;
            foreach(Control c in Controls)c.Enabled=false;
            update.Text="Updating...";
            lastLog="";elapsed.Restart();ticker.Start();
            Status("Updating phone   0:00","Keep the USB cable connected and the phone unlocked.",Ui.Accent);
            bool open=launch.Checked;
            try {
                Result result=await Task.Run(()=>Deploy.Run(sdk,target,open,snapshot));
                lastLog=result.Log;
                finished=result.Success;
                Status(finished ? "Update complete" : "Update failed",
                    finished ? "The SDK reported success. Check your inbox and automatic sync." : result.Message,
                    finished ? Ui.Accent : Ui.Problem);
            } catch(Exception ex) {
                lastLog=ex.Message; Status("Could not finish the update",ex.Message,Ui.Problem);
            } finally {
                busy=false;elapsed.Stop();ticker.Stop();
                foreach(Control c in Controls)c.Enabled=true;
                update.Text=finished ? "Updated" : "Retry update";
                update.Enabled=!finished && snapshot!=null;
                Invalidate();
            }
        }

        string DetailsText()
        {
            var s=new StringBuilder();
            s.AppendLine("STATUS").AppendLine(caption).AppendLine(note);
            if(!String.IsNullOrEmpty(lastLog)) s.AppendLine().AppendLine(lastLog);
            s.AppendLine();
            s.AppendLine("APPX").AppendLine(appPath ?? (Package.IncludedName+" (included in updater 1.1)"));
            if(packageProblem.Length>0)s.AppendLine(packageProblem);
            if(app!=null) s.AppendLine("Version "+app.Version+"   ARM").AppendLine("Input SHA-256").AppendLine(app.Hash);
            if(snapshot!=null && app.Embedded==null) s.AppendLine("Prepared SHA-256").AppendLine(Package.Digest(snapshot));
            s.AppendLine().AppendLine("RELAY");
            if(profile!=null) {
                s.AppendLine(profile.Host).AppendLine(profilePath ?? "Built into the package");
                s.AppendLine("Root SHA-256").AppendLine(profile.Fingerprint);
            } else s.AppendLine(profileProblem.Length>0?profileProblem:"No matching profile");
            s.AppendLine().AppendLine("DEPLOYMENT TOOL").AppendLine(sdk ?? "Not found");
            return s.ToString();
        }

        void ShowDetails(object sender,EventArgs e)
        {
            using(var dialog=new Form {Text="Update details",StartPosition=FormStartPosition.CenterParent,BackColor=Ui.Base,
                    ForeColor=Ui.Ink,Font=Font,ClientSize=new Size(D(525),D(432)),FormBorderStyle=FormBorderStyle.FixedDialog,
                    ShowInTaskbar=false,MinimizeBox=false,MaximizeBox=false}) {
                var info=new TextBox {Bounds=new Rectangle(D(18),D(16),D(489),D(310)),Multiline=true,
                    ReadOnly=true,ScrollBars=ScrollBars.Vertical,Text=DetailsText(),BackColor=Ui.Card,ForeColor=Ui.Ink,
                    Font=Ui.Type(13*scale,false),BorderStyle=BorderStyle.FixedSingle};
                var label=new Label {Text="USB device index (blank for default)",Bounds=new Rectangle(D(18),D(340),D(355),D(27))};
                var field=new TextBox {Text=target=="de"?"":target,MaxLength=5,Bounds=new Rectangle(D(428),D(338),D(78),D(27))};
                var copy=new ActionButton("Copy details",ActionButton.Style.Light,scale,Ui.Base) {Bounds=new Rectangle(D(17),D(378),D(141),D(38))};
                copy.Click+=delegate {try{Clipboard.SetText(info.Text);copy.Text="Copied";}catch(Exception){copy.Text="Copy failed";}};
                var done=new ActionButton("Done",ActionButton.Style.Main,scale,Ui.Base) {Bounds=new Rectangle(D(391),D(378),D(116),D(38))};
                done.Click+=delegate {
                    string v=field.Text.Trim();
                    if(v!="" && !System.Text.RegularExpressions.Regex.IsMatch(v,"^[0-9]{1,5}$")) {
                        MessageBox.Show(dialog,"Enter a device index or leave the field blank.","Device index");
                        return;
                    }
                    target=v==""?"de":v; dialog.Close();
                };
                dialog.Controls.AddRange(new Control[]{info,label,field,copy,done});
                dialog.AcceptButton=done; dialog.ActiveControl=done;
                dialog.ShowDialog(this);Invalidate();
            }
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g=e.Graphics;
            g.SmoothingMode=SmoothingMode.AntiAlias;
            g.ScaleTransform(scale,scale);
            Ui.Logo(g,28,26,54);
            Ui.TextAt(g,"Inbox recovery",new RectangleF(96,20,337,38),25,Ui.Ink,true,false);
            Ui.TextAt(g,"Windows Phone 8.1   /   USB" + (target=="de"?" restore 0.3.10":" device "+target),
                new RectangleF(97,54,342,28),14,Ui.Muted,false,false);
            Ui.Box(g,new RectangleF(28,98,512,90),12,Ui.Card,Ui.Line);
            Ui.FileSymbol(g,51,122);
            string label=appPath==null ? Package.IncludedName : Path.GetFileName(appPath);
            Ui.TextAt(g,label,new RectangleF(103,114,311,30),18,Ui.Ink,true,false);
            string sub=app==null ? "Check the package" :
                "Version "+app.Version+"    /    ARM"+(appPath==null?"    /    Included":"");
            Ui.TextAt(g,sub,new RectangleF(103,144,316,25),14,Ui.Muted,false,false);
            Ui.Tick(g,30,207,profile!=null);
            Ui.TextAt(g,"Relay profile",new RectangleF(62,200,168,36),15,Ui.Ink,true,false);
            string relay=profile!=null ? (profilePath!=null?"Loaded "+Path.GetFileName(profilePath):"Built into APPX") :
                (profileProblem!="" ? "Check profile" : "Waiting for profile");
            Ui.TextAt(g,relay,new RectangleF(234,200,211,36),14,Ui.Muted,false,false);
            Ui.Tick(g,30,256,haveTool);
            Ui.TextAt(g,"Deployment tool",new RectangleF(62,249,171,36),15,Ui.Ink,true,false);
            Ui.TextAt(g,haveTool?"WP8.1 SDK found":"SDK not found",new RectangleF(234,249,211,36),14,Ui.Muted,false,false);
            using(var pen=new Pen(Ui.Line))g.DrawLine(pen,28,300,540,300);
            Ui.TextAt(g,caption,new RectangleF(27,350,515,28),16,statusColor,true,false);
            using(var brush=new SolidBrush(Ui.Muted))
            using(var font=Ui.Type(14,false))
            using(var format=new StringFormat {Trimming=StringTrimming.EllipsisWord,FormatFlags=StringFormatFlags.LineLimit}) {
                g.DrawString(note,font,brush,new RectangleF(28,379,512,42),format);
            }
        }

        protected override void Dispose(bool disposing)
        {
            if(disposing){ticker.Dispose();tips.Dispose();}
            base.Dispose(disposing);
        }
    }
}
