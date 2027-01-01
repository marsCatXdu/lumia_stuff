using System;
using System.Drawing;
using System.Diagnostics;
using System.IO;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace PocketInboxUpdater
{
internal sealed class Setup : Form
{
    static readonly Color Ink = Color.FromArgb(19, 38, 50), Sub = Color.FromArgb(68, 88, 98);
    static readonly Color Accent = Color.FromArgb(0, 103, 92), Mint = Color.FromArgb(221, 244, 238);
    static readonly Color Paper = Color.FromArgb(241, 245, 246), White = Color.White;
    static readonly Color Error = Color.FromArgb(163, 46, 23);
    readonly Label status, relay, fingerprint, tool;
    readonly Button deploy, save;
    string sdk;
    Profile profile;
    byte[] prepared;
    bool busy;

    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Setup());
    }

    static Font Face(int size, bool bold = false, bool mono = false)
    {
        return new Font(mono ? "Consolas" : "Segoe UI", size, bold ? FontStyle.Bold : FontStyle.Regular,
                        GraphicsUnit.Pixel);
    }

    Label TextAt(string text, int x, int y, int w, int h, int size, Color color, bool bold = false)
    {
        var item = new Label { Text = text,         Font = Face(size, bold),
                               ForeColor = color,   TextAlign = ContentAlignment.MiddleLeft,
                               UseMnemonic = false, AutoEllipsis = true,
                               BackColor = White,   Bounds = new Rectangle(x, y, w, h) };
        Controls.Add(item);
        return item;
    }

    Button ActionAt(string title, int x, int y, int width, EventHandler run, bool primary = false)
    {
        var button = new Button { Text = title,
                                  ForeColor = primary ? White : Accent,
                                  BackColor = primary ? Accent : Mint,
                                  FlatStyle = FlatStyle.Flat,
                                  Font = Face(14, true),
                                  Bounds = new Rectangle(x, y, width, 38),
                                  Cursor = Cursors.Hand,
                                  UseVisualStyleBackColor = false };
        button.FlatAppearance.BorderSize = 0;
        button.FlatAppearance.MouseOverBackColor =
            primary ? Color.FromArgb(0, 83, 73) : Color.FromArgb(199, 234, 225);
        button.Click += run;
        Controls.Add(button);
        return button;
    }

    void Heading(string n, string title, int y)
    {
        TextAt(n, 26, y, 36, 30, 14, Accent, true);
        TextAt(title, 63, y, 425, 30, 19, Ink, true);
    }

    internal Setup()
    {
        Text = "Pocket Inbox   |   Lumia 1020";
        Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        ClientSize = new Size(674, 622);
        AutoScaleMode = AutoScaleMode.None;
        BackColor = White;
        StartPosition = FormStartPosition.CenterScreen;
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        TextAt("Pocket Inbox", 23, 9, 305, 42, 29, White, true).BackColor = Ink;
        var version = TextAt("LUMIA 1020    /    WP 8.1    /    0.3.17", 335, 15, 312, 31, 13,
                             Color.FromArgb(150, 230, 213), true);
        version.TextAlign = ContentAlignment.MiddleRight;
        version.BackColor = Ink;
        TextAt("", 0, 0, 674, 62, 13, White).BackColor = Ink;

        Heading("01", "Verify the timer files", 79);
        TextAt(@"Select TimeBrokerServer.dll in MainOS\Windows\System32", 63, 111, 424, 23, 14, Sub);
        TextAt("Check before and after copying both DLLs. Read only.", 63, 134, 424, 21, 14, Sub);
        ActionAt("Verify DLLs", 495, 106, 152, Verify, true);
        TextAt("", 25, 173, 622, 1, 11, Sub).BackColor = Paper;

        Heading("02", "Check the phone and set the interval", 188);
        TextAt("Boot the 1020 normally. Connect only this phone by USB.", 63, 222, 424, 23, 14, Sub);
        TextAt("Read the policy with Check before using Trial.", 63, 245, 424, 22, 14, Sub);
        ActionAt("Install Check", 495, 187, 152, delegate { Install(Target.Check); });
        ActionAt("Install Trial", 495, 234, 152, delegate { Install(Target.Trial); });
        TextAt("", 25, 283, 622, 1, 11, Sub).BackColor = Paper;

        Heading("03", "Set up the inbox", 296);
        relay = TextAt("Choose the original relay.txt from your working setup.", 63, 330, 420, 26, 14, Sub);
        ActionAt("Choose profile", 495, 318, 152, Choose);
        fingerprint = TextAt("The relay root fingerprint will appear here.", 63, 365, 583, 25, 13, Sub);
        TextAt("Verify the root, then copy LumiaRoot.cer by USB and open it on the 1020.", 63, 394, 584, 25,
               14, Sub);
        save = ActionAt("Save phone files", 64, 432, 176, Export);
        deploy = ActionAt("Install Pocket Inbox", 253, 432, 201, delegate { Install(Target.Inbox); }, true);
        SetReady(false);

        tool = TextAt("", 25, 499, 460, 32, 14, Ink, true);
        tool.BackColor = Paper;
        ActionAt("Locate SDK", 495, 496, 152, Locate);
        status = TextAt("", 25, 544, 622, 64, 14, Sub);
        status.BackColor = Paper;
        status.TextAlign = ContentAlignment.TopLeft;
        TextAt("", 0, 485, 674, 137, 14, Sub).BackColor = Paper;
        sdk = Discovery.FindSdk();
        UpdateSdk();
        Note("Read START-HERE.txt first. This tool checks the DLLs on the phone. You copy the pair manually while MainOS is mounted.");
        string file = Discovery.FindProfile(AppDomain.CurrentDomain.BaseDirectory, null);
        if (file != null)
            LoadProfile(file);
    }

    void Note(string text, bool failed = false)
    {
        status.ForeColor = failed ? Error : Sub;
        status.Text = text;
    }

    void Problem(Exception ex)
    {
        Note(ex.Message, true);
    }

    void UpdateSdk()
    {
        tool.Text = Discovery.IsSdk(sdk) ? "WP 8.1 deployment tool found"
                                         : "WP 8.1 SDK needed for USB installation only";
    }

    void Locate(object sender, EventArgs e)
    {
        using (var file =
                   new OpenFileDialog { Title = "Locate AppDeployCmd.exe from your WP 8.1 SDK",
                                        Filter = "WP 8.1 SDK|AppDeployCmd.exe", RestoreDirectory = true })
        {
            if (file.ShowDialog(this) != DialogResult.OK)
                return;
            if (!Discovery.IsSdk(file.FileName))
            {
                Note("Select the installed WP 8.1 SDK's AppDeployCmd.exe.", true);
                return;
            }
            sdk = file.FileName;
            UpdateSdk();
            try
            {
                Discovery.RememberSdk(sdk);
            }
            catch (Exception)
            {
                Note("SDK selected for this session only.");
            }
        }
    }

    void Verify(object sender, EventArgs e)
    {
        try
        {
            using (var input = new OpenFileDialog {
                Title = "Select TimeBrokerServer.dll on the Lumia 1020 MainOS volume",
                Filter = "Lumia timer broker|TimeBrokerServer.dll", RestoreDirectory = true,
                CheckFileExists = true, DereferenceLinks = false
            })
            {
                if (input.ShowDialog(this) != DialogResult.OK)
                    return;
                if (!String.Equals(Path.GetFileName(input.FileName), Kit.Anchor,
                                   StringComparison.OrdinalIgnoreCase))
                    throw new InvalidDataException("Select TimeBrokerServer.dll.");
                string folder = Path.GetDirectoryName(input.FileName);
                string summary;
                Kit.Pair state = Kit.Verify(folder, out summary);
                string result;
                bool warning = true;
                if (state == Kit.Pair.Mixed)
                    result = "Mixed pair. Keep the phone offline and restore both originals before booting.";
                else if (state == Kit.Pair.Unknown)
                    result = "Unexpected file. Stop and check the selected drive and your original backup.";
                else
                {
                    try { Kit.CheckKit(AppDomain.CurrentDomain.BaseDirectory); }
                    catch (Exception ex) {
                        Note(summary + "\r\nCheck the extracted kit. " + ex.Message, true);
                        return;
                    }
                    warning = false;
                    result = state == Kit.Pair.Original
                          ? "Original pair verified. For setup, copy both files from Install and verify again."
                          : "Patched pair verified. Safely exit mass storage, boot normally and open Timer Check.";
                }
                Note(summary + "\r\n" + result, warning);
                MessageBox.Show(this, folder + "\r\n\r\n" + summary + "\r\n\r\n" + result,
                                "Lumia 1020   /   SHA-256 verification", MessageBoxButtons.OK,
                                warning ? MessageBoxIcon.Warning : MessageBoxIcon.Information);
            }
        }
        catch (Exception ex)
        {
            Problem(ex);
        }
    }

    void Choose(object sender, EventArgs e)
    {
        using (var file = new OpenFileDialog { Title = "Open the existing public relay profile",
                                               Filter = "Pocket Bridge profile|relay.txt|Text files|*.txt",
                                               RestoreDirectory = true })
        {
            if (file.ShowDialog(this) == DialogResult.OK)
                LoadProfile(file.FileName);
        }
    }

    void SetReady(bool ready)
    {
        save.Enabled = deploy.Enabled = ready;
        deploy.BackColor = ready ? Accent : Paper;
        save.BackColor = ready ? Mint : Paper;
        deploy.ForeColor = ready ? White : Sub;
        save.ForeColor = ready ? Accent : Sub;
    }

    internal void LoadProfile(string file)
    {
        SetReady(false);
        profile = null;
        prepared = null;
        relay.Text = "Choose the original relay.txt from your working setup.";
        fingerprint.Text = "The relay root fingerprint will appear here.";
        try
        {
            Profile loaded = Profile.Load(file);
            prepared = Package.Included().Prepare(loaded);
            profile = loaded;
            relay.Text = profile.Host + "     /     Root SHA-256 below";
            fingerprint.Font = Face(13, false, true);
            fingerprint.Text = profile.Fingerprint;
            SetReady(true);
            Note("Check the fingerprint against your trusted relay setup before installing the " +
                 "certificate. Enter the Lumia code only on the phone.");
        }
        catch (Exception ex)
        {
            Problem(ex);
        }
    }

    void Export(object sender, EventArgs e)
    {
        if (profile == null)
            return;
        using (var dest = new FolderBrowserDialog {
            Description =
                "Choose a folder on the PC. A new subfolder will contain LumiaRoot.cer and your APPX."
        })
        {
            if (dest.ShowDialog(this) != DialogResult.OK)
                return;
            try
            {
                string folder = Kit.Export(dest.SelectedPath, profile, prepared);
                Note("Saved the certificate and personalized APPX in " + folder);
                Process.Start("explorer.exe", "\"" + folder + "\"");
            }
            catch (Exception ex)
            {
                Problem(ex);
            }
        }
    }

    protected override void OnFormClosing(FormClosingEventArgs e)
    {
        if (busy && e.CloseReason == CloseReason.UserClosing)
        {
            e.Cancel = true;
            return;
        }
        base.OnFormClosing(e);
    }

    enum Target { Check, Trial, Inbox }
    async void Install(Target target)
    {
        bool inbox = target == Target.Inbox;
        bool trial = target == Target.Trial;
        if (busy || (inbox && profile == null))
            return;
        if (!Discovery.IsSdk(sdk))
            Locate(null, EventArgs.Empty);
        if (!Discovery.IsSdk(sdk))
            return;
        string app = inbox ? "Pocket Inbox" : trial ? "Lumia Timer Trial" : "Lumia Timer Check";
        string message =
            "Connect only the unlocked Lumia 1020, booted normally. Disconnect the 925.\r\n\r\n" +
            (inbox ? "Use only for a fresh install. For an existing inbox, use the in-place updater " +
                     "instead.\r\nRelay  " +
                         profile.Host
                   : trial ? "Timer Trial can change the system-wide PolicyPeriod after confirmation on the phone. " +
                             "Use it only with a recorded 1800000 ms baseline. A shorter period can drain the battery."
                   : "This separate test app reads the policy and checks the timer. It does not register a " +
                     "task.") +
            "\r\n\r\nInstall " + app + " on the connected phone?";
        if (MessageBox.Show(this, message, "USB installation", MessageBoxButtons.YesNo,
                            MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
            return;
        try
        {
            busy = true;
            Enabled = false;
            Note("Installing " + app + ". Keep the phone unlocked and connected.");
            byte[] bytes = inbox ? prepared : Kit.App(trial);
            Result result = await Task.Run(() => Deploy.Run(sdk, "de", false, bytes, true));
            Enabled = true;
            if (result.Success)
            {
                Note(inbox ? "Open Pocket Inbox and use your existing w/ code. Allow background access and try sync."
                           : trial ? "Use Timer Trial only from a known 1800000 ms baseline. See START-HERE.txt for the steps."
                           : "Open Lumia Timer Check. Record the current PolicyPeriod and both timer results.");
            }
            else
            {
                Note(result.Message, true);
                MessageBox.Show(this, result.Log.Substring(0, Math.Min(result.Log.Length, 1500)),
                                "SDK response", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }
        catch (Exception ex)
        {
            Problem(ex);
        }
        finally
        {
            Enabled = true;
            busy = false;
        }
    }
}
}
