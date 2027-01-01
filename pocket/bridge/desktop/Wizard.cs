using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Windows.Forms;
using System.Threading.Tasks;
using System.Reflection;

namespace PocketInboxUpdater
{
internal sealed class Wizard : Form
{
    internal static Color C(string hex)
    {
        return ColorTranslator.FromHtml("#" + hex);
    }
    static readonly Color Ink = C("152D3C"), Dim = C("536775"), Navy = C("112635"), Green = C("007764"),
                          Mint = C("73E5C5"), Pale = C("E4F5F0"), Steel = C("EAF0F4"), Muted = C("9DB1BE");
    internal static Font F(float px, bool bold = false)
    {
        return new Font("Segoe UI", px, bold ? FontStyle.Bold : FontStyle.Regular, GraphicsUnit.Pixel);
    }
    readonly Panel main = new Panel(), nav = new Panel();
    Label status;
    readonly System.Collections.Generic.List<Tuple<Rectangle, Color>> boxes =
        new System.Collections.Generic.List<Tuple<Rectangle, Color>>();
    int page;
    bool busy, fresh, healthy;
    string chosen = "", ip = "", port = "8443", sshPort = "22", user = "root", keyFile = "", zone = "auto",
           last = "", result = "", details = "";
    Workspace current;
    TextBox ipBox, portBox, fileBox, nameBox, sshBox, passBox, keyBox, phraseBox, sudoBox, zoneBox;
    CheckBox firewall;
    public Wizard()
    {
        Text = "Pocket Bridge Setup";
        ClientSize = new Size(930, 634);
        FormBorderStyle = FormBorderStyle.FixedSingle;
        MaximizeBox = false;
        StartPosition = FormStartPosition.CenterScreen;
        AutoScaleMode = AutoScaleMode.None;
        Font = F(15);
        BackColor = Color.White;
        try
        {
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
        }
        catch
        {
        }
        nav.SetBounds(0, 0, 222, 634);
        nav.BackColor = Navy;
        nav.Paint += PaintNav;
        nav.MouseClick += (s, e) =>
        {
            if (busy || e.Y < 163 || e.Y >= 343)
                return;
            int n = (e.Y - 163) / 60;
            if (n == 0)
                ProfilePage();
            else if (current != null)
            {
                if (n == 1)
                    ServerPage();
                else
                    PhonesPage();
            }
        };
        main.SetBounds(222, 0, 708, 634);
        Controls.Add(main);
        Controls.Add(nav);
        FormClosing += (s, e) =>
        {
            if (busy)
            {
                e.Cancel = true;
                return;
            }
        };
        main.Paint += (s, e) =>
        {
            foreach (var box in boxes)
                using (var brush = new SolidBrush(box.Item2)) e.Graphics.FillRectangle(brush, box.Item1);
        };
        chosen = Workspace.Recent;
        fresh = false;
        ProfilePage();
    }
    void PaintNav(object sender, PaintEventArgs e)
    {
        var g = e.Graphics;
        g.SmoothingMode = SmoothingMode.AntiAlias;
        using (var pen = new Pen(Mint, 2.6f))
        {
            g.DrawRectangle(pen, 27, 34, 34, 25);
            g.DrawLines(pen, new[] { new Point(27, 35), new Point(44, 48), new Point(61, 35) });
            g.DrawLine(pen, 69, 39, 77, 39);
            g.DrawLine(pen, 69, 47, 86, 47);
            g.DrawLine(pen, 69, 55, 77, 55);
        }
        Draw(g, "Pocket Bridge", 24, 73, 24, true, Color.White);
        Draw(g, "SETUP   /   1.0", 26, 111, 12, true, Muted);
        string[] titles = { "Relay profile", "Fedora server", "Phones" };
        for (int i = 0; i < 3; i++)
        {
            int top = 166 + i * 60;
            bool on = i == page;
            if (on)
                using (var b = new SolidBrush(C("213F4B"))) g.FillRectangle(b, 0, top, 222, 53);
            if (on)
                using (var b = new SolidBrush(Mint)) g.FillRectangle(b, 0, top, 4, 53);
            using (var b = new SolidBrush(on ? Mint : C("294451"))) g.FillEllipse(b, 24, top + 12, 29, 29);
            Draw(g, (i + 1).ToString(), 32, top + 16, 15, true, on ? Navy : Muted);
            Draw(g, titles[i], 64, top + 15, 16, true, on ? Color.White : Muted);
        }
        using (var pen = new Pen(C("31505E"))) g.DrawLine(pen, 25, 506, 196, 506);
        Draw(g,
             current == null ? "SERVER"
             : healthy       ? "HTTPS VERIFIED"
                             : "RELAY ADDRESS",
             24, 529, 12, true, current == null || !healthy ? Muted : Mint);
        Draw(g, current == null ? "Fedora Server" : current.Profile.Host, 24, 552, 14, true, Color.White);
        Draw(g, "Linux  /  x86-64", 24, 578, 13, false, Muted);
    }
    static void Draw(Graphics g, string s, int x, int y, int size, bool bold, Color c)
    {
        using (Font f = F(size, bold)) TextRenderer.DrawText(g, s, f, new Point(x, y), c,
                                                             TextFormatFlags.NoPadding | TextFormatFlags.NoPrefix);
    }
    Label L(string text, int x, int y, int w, int h, int size = 15, bool bold = false, Color? color = null)
    {
        var l = new Label {
            Text = text,         Font = F(size, bold), ForeColor = color ?? Ink, BackColor = Color.Transparent,
            UseMnemonic = false, AutoEllipsis = true
        };
        l.SetBounds(x, y, w, h);
        foreach (var box in boxes)
            if (box.Item1.Contains(x, y))
                l.BackColor = box.Item2;
        main.Controls.Add(l);
        return l;
    }
    Button B(string text, int x, int y, int w, Action act, bool primary = false, int h = 42)
    {
        var btn = new Button { Text = text,
                               Font = F(15, true),
                               BackColor = primary ? Green : Steel,
                               FlatStyle = FlatStyle.Flat,
                               ForeColor = primary ? Color.White : Ink,
                               Cursor = Cursors.Hand,
                               UseVisualStyleBackColor = false };
        btn.FlatAppearance.BorderSize = 0;
        btn.SetBounds(x, y, w, h);
        btn.Click += (s, e) =>
        {
            if (!busy)
                try
                {
                    act();
                }
                catch (Exception ex)
                {
                    Error(ex.Message);
                }
        };
        main.Controls.Add(btn);
        return btn;
    }
    TextBox T(int x, int y, int w, string value = "", bool secret = false)
    {
        var t = new TextBox { Font = F(17), Text = value, BorderStyle = BorderStyle.FixedSingle, ForeColor = Ink,
                              UseSystemPasswordChar = secret };
        t.SetBounds(x, y, w, 31);
        main.Controls.Add(t);
        return t;
    }
    void Box(int y, int h, Color c)
    {
        boxes.Add(Tuple.Create(new Rectangle(36, y, 636, h), c));
    }
    void Line(int y)
    {
        Box(y, 1, Steel);
    }
    void Start(int index, string title, string desc, string back, Action backAction, string forward,
               Action forwardAction)
    {
        SuspendLayout();
        main.SuspendLayout();
        while (main.Controls.Count > 0)
            main.Controls[0].Dispose();
        boxes.Clear();
        page = index;
        nav.Invalidate();
        AcceptButton = null;
        L(title, 34, 30, 640, 47, 31, true);
        L(desc, 36, 84, 636, 52, 16, false, Dim);
        Line(555);
        if (back != null)
            B(back, 36, 572, 125, backAction);
        status = L("", back == null ? 36 : 176, 574, back == null ? 431 : 304, 45, 13, false, Dim);
        B(forward, 488, 572, 184, forwardAction, index != 1 || forward != "Phone files" || healthy);
    }
    void Finish()
    {
        main.ResumeLayout(true);
        main.Invalidate();
        ResumeLayout(true);
    }
    void Error(string msg)
    {
        MessageBox.Show(this, msg, "Pocket Bridge Setup", MessageBoxButtons.OK, MessageBoxIcon.Warning);
    }
    async void Work<TValue>(string msg, Func<TValue> job, Action<TValue> done)
    {
        if (busy)
            return;
        busy = true;
        status.Text = msg;
        main.Enabled = false;
        Cursor = Cursors.WaitCursor;
        try
        {
            var result = await Task.Run(job);
            busy = false;
            status.Text = "";
            main.Enabled = true;
            Cursor = Cursors.Default;
            done(result);
        }
        catch (Exception e)
        {
            busy = false;
            main.Enabled = true;
            Cursor = Cursors.Default;
            status.Text = "";
            Error(e.Message);
        }
    }
    string Pick(string title, string spec)
    {
        using (var d = new OpenFileDialog { Title = title, Filter = spec, CheckFileExists = true,
                                            RestoreDirectory = true })
        {
            return d.ShowDialog(this) == DialogResult.OK ? d.FileName : null;
        }
    }
    void ProfilePage()
    {
        Start(0, "Set up your relay",
              "Use the profile from a working relay, or create a new one for an empty VPS.", null, null,
              fresh ? "Create profile" : "Open profile", LoadProfile);
        B("Use existing relay", 36, 144, 312, () => Choose(false), !fresh, 52);
        B("New relay", 360, 144, 312, () => Choose(true), fresh, 52);
        if (!fresh)
        {
            L("Relay profile", 36, 227, 621, 25, 15, true);
            fileBox = T(36, 257, 512, chosen);
            fileBox.AccessibleName = "Path to relay.txt";
            B("Browse...", 560, 253, 112,
              () =>
              {
                  var f = Pick("Open your original relay profile", "Relay profile|relay.txt|Text file|*.txt");
                  if (f != null)
                      fileBox.Text = f;
              },
              false, 36);
            L("Look in the ready folder from your original Pocket Bridge setup.", 36, 300, 626, 40, 14, false,
              Dim);
            Box(353, 120, Pale);
            L("Your pairing stays intact", 54, 370, 602, 27, 17, true, Green);
            L("Open relay.txt to check HTTPS or prepare the phone apps. The server changes only if you confirm " +
              "deployment over SSH.",
              54, 404, 588, 60, 15, false, Ink);
        }
        else
        {
            L("Public IPv4 address", 36, 226, 400, 25, 15, true);
            L("HTTPS port", 498, 226, 166, 25, 15, true);
            ipBox = T(36, 256, 443, ip);
            portBox = T(498, 256, 174, port);
            ipBox.AccessibleName = "Public IPv4 address";
            portBox.AccessibleName = "HTTPS port";
            L("One inbound TCP port. No domain, Certbot, port 80 or port 443 needed.", 36, 300, 636, 44, 14, false,
              Dim);
            Box(353, 120, Pale);
            L("New phone pairing", 54, 370, 574, 27, 17, true, Green);
            L("The wizard creates a private IP certificate and two new pairing codes on this PC. If your phones " +
              "already work, choose Use existing relay.",
              54, 404, 596, 60, 15);
        }
        L("Fedora 38 is out of support. Use a supported Fedora release for public service.", 36, 499, 636, 48, 14,
          false, C("8B5422"));
        Finish();
    }
    void Choose(bool create)
    {
        if (fresh == create)
            return;
        if (fresh)
        {
            ip = ipBox.Text.Trim();
            port = portBox.Text.Trim();
        }
        else
            chosen = fileBox.Text.Trim();
        fresh = create;
        ProfilePage();
    }
    void LoadProfile()
    {
        if (fresh)
        {
            ip = ipBox.Text.Trim();
            port = portBox.Text.Trim();
        }
        else
        {
            chosen = fileBox.Text.Trim();
            if (chosen == "")
            {
                Error("Choose your existing relay.txt first.");
                return;
            }
        }
        Work("Preparing your private setup and phone files...",
             () => Workspace.Load(fresh ? null : chosen, ip, port),
             w =>
             {
                 current = w;
                 chosen = Path.Combine(w.Files, "relay.txt");
                 fresh = false;
                 healthy = false;
                 details = last = result = "";
                 user = "root";
                 sshPort = "22";
                 keyFile = "";
                 zone = w.Created ? "auto" : "skip";
                 ServerPage();
             });
    }
    void ServerPage()
    {
        Start(1, "Fedora server",
              current.Created
                  ? "Your new profile is saved on this PC. Deploy it to the VPS, then check the public connection."
                  : "Check your existing relay first. You can keep using it without reinstalling anything.",
              "Back", ProfilePage, "Phone files", PhonesPage);
        Box(142, 114, healthy ? Pale : Steel);
        L(healthy ? "CONNECTED" : "PRIVATE HTTPS", 56, 158, 366, 23, 13, true, healthy ? Green : Dim);
        L(current.Profile.Host, 54, 185, 435, 45, current.Profile.Host.Length > 26 ? 22 : 26, true);
        var check = B("Check HTTPS", 495, 174, 157, Check, !current.Created && !healthy, 46);
        if (current.Created || healthy)
            check.BackColor = Color.White;
        L(result.Length > 0 ? result : "The test verifies the IP address, certificate, TLS 1.2 and relay health.",
          36, 272, 636, 69, 15, false, healthy ? Green : Dim);
        Line(341);
        L(current.CanPair ? "Install or update" : "Upgrade the relay", 36, 362, 272, 33, 20, true);
        B("Save Linux kit", 322, 356, 164, SaveKit);
        B("SSH setup", 499, 356, 173, SSHPage, current.Created && !healthy);
        L("SSH setup installs one service with built-in HTTPS and backs up an existing relay. To transfer the " +
          "files yourself, choose Save Linux kit.",
          36, 408, 630, 63, 15, false, Dim);
        if (details != "")
            B("View log", 36, 491, 112,
              () =>
                  MessageBox.Show(this, details, "Server setup", MessageBoxButtons.OK, MessageBoxIcon.Information),
              false, 37);
        L("Allow inbound TCP " + current.Profile.Port + " in your VPS provider’s firewall.",
          details != "" ? 164 : 36, 499, details != "" ? 503 : 636, 41, 14, true, Dim);
        Finish();
    }
    void Check()
    {
        Work("Checking public HTTPS...",
             () =>
             {
                 try
                 {
                     return new[] { "ok", current.Check() };
                 }
                 catch (Exception e)
                 {
                     return new[] { "fail", e.Message };
                 }
             },
             r =>
             {
                 healthy = r[0] == "ok";
                 result = healthy ? "HTTPS and relay health passed. Certificate expires " + r[1] + " UTC. " +
                                        (current.CanPair ? "Next, open Phone files for your codes and Lumia app."
                                                         : "Already paired? You can close this wizard.")
                                  : "Check failed. Verify TCP " + current.Profile.Port +
                                        (" at your VPS provider and confirm that this is the original profile. " +
                                         "See View log for details.");
                 if (!healthy)
                     details = (last + "\n\n" + r[1]).Trim();
                 else
                     details = last;
                 ServerPage();
             });
    }
    void SaveKit()
    {
        string risk = current.CanPair
                          ? "This archive contains the private server TLS key and credential hashes in plain " +
                            "form. Use a private folder outside cloud sync. Never send it to either phone."
                          : "This archive contains the Linux app and public relay profile. It can upgrade only " +
                            "an existing server with this exact pairing.";
        string tip = "Use this option only if you want to upload and install the server yourself. SSH setup " +
                     "handles these steps automatically.\n\n";
        if (MessageBox.Show(this, tip + risk + "\n\nSave a Linux kit?", "Manual server setup",
                            MessageBoxButtons.YesNo, MessageBoxIcon.Warning,
                            MessageBoxDefaultButton.Button2) != DialogResult.Yes)
            return;
        using (var d = new SaveFileDialog { Title = "Save the Linux server kit privately",
                                            FileName = "PocketBridge-Linux.tar.gz",
                                            Filter = "Linux setup kit|*.tar.gz", RestoreDirectory = true,
                                            OverwritePrompt = false })
        {
            if (d.ShowDialog(this) != DialogResult.OK)
                return;
            string path = d.FileName;
            if (File.Exists(path))
            {
                Error("Choose a new file name. Existing kits are kept intact.");
                return;
            }
            Work("Saving the Linux kit...", () => current.ExportServer(path),
                 r =>
                 {
                     string flag = current.CanPair ? "auto" : "skip";
                     MessageBox.Show(this,
                                     "Upload the archive privately to an empty folder on the Fedora VPS. Open a " +
                                     "shell there and unpack it with tar -xzf followed by its filename. Then " +
                                     "run\n\nsudo ./pocketbridge install setup.input " +
                                         flag +
                                         ("\n\nReturn here and use Check HTTPS. Remove any unneeded private " +
                                          "copies of the archive and setup.input."),
                                     "Linux kit saved", MessageBoxButtons.OK, MessageBoxIcon.Information);
                 });
        }
    }
    void SSHPage()
    {
        Start(1, "Deploy over SSH",
              "Connect to " + current.Profile.Address +
                  (". Verify the SSH fingerprint against your provider’s console before you authorize " +
                   "installation."),
              "Back", ServerPage, "Verify host", Probe);
        L("SSH user", 36, 145, 210, 22, 14, true);
        L("SSH port", 281, 145, 101, 22, 14, true);
        L("Login password", 404, 145, 268, 22, 14, true);
        nameBox = T(36, 170, 228, user);
        sshBox = T(281, 170, 105, sshPort);
        passBox = T(404, 170, 268, "", true);
        L("OpenSSH private key   (optional)", 36, 220, 590, 22, 14, true);
        keyBox = T(36, 246, 516, keyFile);
        B("Browse...", 563, 242, 109,
          () =>
          {
              var f = Pick("SSH private key on this PC", "Private key|*.*");
              if (f != null)
                  keyBox.Text = f;
          },
          false, 36);
        L("Key passphrase   (if encrypted)", 36, 297, 308, 22, 14, true);
        L("sudo password   (if required)", 364, 297, 308, 22, 14, true);
        phraseBox = T(36, 322, 304, "", true);
        sudoBox = T(364, 322, 308, "", true);
        Action update = () =>
        {
            bool k = keyBox.Text.Trim() != "";
            passBox.Enabled = !k;
            phraseBox.Enabled = k;
            sudoBox.Enabled = nameBox.Text.Trim() != "root";
        };
        nameBox.TextChanged += (s, e) => update();
        keyBox.TextChanged += (s, e) => update();
        update();
        Line(376);
        firewall = new CheckBox { Text = "Allow TCP " + current.Profile.Port + " in firewalld",
                                  Checked = zone != "skip", Font = F(15, true), ForeColor = Ink };
        firewall.SetBounds(36, 395, 373, 33);
        main.Controls.Add(firewall);
        L("Zone", 427, 402, 57, 24, 14, true);
        zoneBox = T(485, 398, 187, zone == "skip" ? "auto" : zone);
        zoneBox.Enabled = firewall.Checked;
        firewall.CheckedChanged += (s, e) => zoneBox.Enabled = firewall.Checked;
        L("Auto uses the default route’s interface. Allow the same port in your VPS provider’s firewall.", 36, 439,
          636, 46, 14, false, Dim);
        L("Passwords are used for this session only. The private SSH key stays on this PC.", 36, 498, 636, 48, 14,
          false, Dim);
        Finish();
    }
    void Probe()
    {
        user = nameBox.Text.Trim();
        sshPort = sshBox.Text.Trim();
        keyFile = keyBox.Text.Trim();
        zone = firewall.Checked ? zoneBox.Text.Trim() : "skip";
        if (keyFile == "" && passBox.Text == "")
        {
            Error("Enter the SSH login password or select an OpenSSH private key.");
            return;
        }
        if (zone == "" || (firewall.Checked && zone == "skip"))
        {
            Error("Enter auto or the external firewalld zone name.");
            return;
        }
        Work("Reading the SSH host key...", () => current.Probe(sshPort, user),
             pin =>
             {
                 string intro =
                     "SSH host    " + user + "@" + current.Profile.Address + ":" + sshPort + "\n\n" + pin +
                     ("\n\nDoes this SHA-256 fingerprint match the host key in your provider’s console? You can " +
                      "list host keys there with\n\nfor f in /etc/ssh/ssh_host_*_key.pub; do ssh-keygen -lf " +
                      "\"$f\"; done\n\n") +
                     "Yes installs or upgrades Pocket Bridge on TCP " + current.Profile.Port +
                     ". A previous Pocket Bridge service may briefly stop. " +
                     (zone == "skip" ? "No firewall changes."
                                     : "Allow that port in firewalld (" + zone + "), now and permanently.") +
                     "\n\nUse No if the key differs or you cannot verify it.";
                 if (MessageBox.Show(this, intro, "Verify the host and deploy", MessageBoxButtons.YesNo,
                                     MessageBoxIcon.Warning, MessageBoxDefaultButton.Button2) != DialogResult.Yes)
                     return;
                 string pw = keyFile == "" ? passBox.Text : "", ph = keyFile != "" ? phraseBox.Text : "",
                        su = user != "root" ? sudoBox.Text : "";
                 passBox.Clear();
                 phraseBox.Clear();
                 sudoBox.Clear();
                 Work("Installing and checking the relay...",
                      () => current.Apply(sshPort, user, pin, pw, keyFile, ph, su, zone),
                      log =>
                      {
                          last = details = log;
                          healthy = false;
                          result = "Local check passed. Verifying public HTTPS...";
                          ServerPage();
                          Check();
                      });
             });
    }
    void OpenFiles()
    {
        Process.Start(new ProcessStartInfo(current.Files) { UseShellExecute = true });
    }
    void PhonesPage()
    {
        Start(2, "Connect the phones",
              "Phone files contains the profile, public root and Lumia app. Keep your pairing codes " +
              "private.",
              "Server", ServerPage, "Open files", OpenFiles);
        Line(135);
        L("Android", 36, 150, 404, 32, 21, true);
        L("Use your own sender build. Import relay.txt, enter the Android code, allow notification access, " +
          "select apps and send a sample.",
          36, 189, 616, 62, 15, false, Dim);
        Line(251);
        L("Lumia 925", 36, 269, 329, 32, 21, true);
        B("USB deploy", 500, 264, 172, DeployPhone);
        L("For a new pairing, verify LumiaRoot.cer below, then open and install it on the phone. Deploy by USB " +
          "and enter the Lumia code. Already paired? Skip this step.",
          36, 316, 629, 64, 15, false, Dim);
        L("ROOT CERTIFICATE    /    SHA-256", 36, 389, 613, 22, 12, true, Green);
        var digest = L(current.Profile.Fingerprint, 36, 415, 634, 30, 15, true);
        digest.Font = new Font(FontFamily.GenericMonospace, 15, FontStyle.Bold, GraphicsUnit.Pixel);
        if (current.CanPair)
        {
            B("Pairing codes", 36, 473, 170, ShowCodes);
            L("Save both codes in your password manager. This PC protects the local copy with your Windows " +
              "account.",
              224, 471, 445, 65, 14, false, Dim);
        }
        else
        {
            L("Already paired? Keep your original codes. The public profile cannot recover a lost phone code.", 36,
              476, 622, 64, 15, false, Dim);
        }
        status.Text = healthy ? "HTTPS verified" : "Public HTTPS not verified";
        Finish();
    }
    void ShowCodes()
    {
        var secret = current.Private();
        using (var dialog =
                   new Form { Text = "Private pairing codes", StartPosition = FormStartPosition.CenterParent,
                              FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
                              MinimizeBox = false, ClientSize = new Size(632, 340), Font = F(15),
                              BackColor = Color.White })
        {
            for (int i = 0; i < 2; i++)
            {
                var l = new Label { Text = i == 0 ? "Android   /   a" : "Lumia   /   w", ForeColor = Ink,
                                    Font = F(16, true) };
                l.SetBounds(22, 20 + 112 * i, 560, 27);
                var t =
                    new TextBox { ReadOnly = true, ShortcutsEnabled = true, Multiline = true, Text = secret[i + 1],
                                  Font = new Font(FontFamily.GenericMonospace, 15, GraphicsUnit.Pixel) };
                t.SetBounds(24, 52 + 112 * i, 584, 60);
                dialog.Controls.Add(l);
                dialog.Controls.Add(t);
            }
            var note = new Label { Text = "Each code includes the shared message key. Keep these off the VPS. " +
                                          "If you copy a code, check clipboard history and device sync.",
                                   ForeColor = Dim };
            note.SetBounds(22, 238, 456, 90);
            dialog.Controls.Add(note);
            var b = new Button { Text = "Close", DialogResult = DialogResult.OK, BackColor = Green,
                                 ForeColor = Color.White, FlatStyle = FlatStyle.Flat };
            b.SetBounds(496, 253, 112, 44);
            dialog.Controls.Add(b);
            dialog.CancelButton = b;
            dialog.ShowDialog(this);
        }
    }
    void DeployPhone()
    {
        var sdk = Discovery.FindSdk();
        if (sdk == null)
        {
            sdk = Pick("Locate the Windows Phone 8.1 SDK deployment tool", "AppDeployCmd.exe|AppDeployCmd.exe");
            if (sdk == null)
                return;
            if (!Discovery.IsSdk(sdk))
            {
                Error("Select the SDK's AppDeployCmd.exe.");
                return;
            }
            Discovery.RememberSdk(sdk);
        }
        var answer = MessageBox.Show(
            this,
            "Is Pocket Inbox already installed on this Lumia?\n\nYes updates it in place. No performs a first " +
            "install on an empty phone. Connect by USB and unlock the screen first.",
            "Pocket Inbox 0.3.16", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question,
            MessageBoxDefaultButton.Button1);
        if (answer == DialogResult.Cancel)
            return;
        Work("Deploying the Lumia app...", () => current.Lumia(answer == DialogResult.Yes, sdk),
             r => MessageBox.Show(this, r.Message + (r.Success ? "" : "\n\n" + r.Log), "Lumia deployment",
                                  MessageBoxButtons.OK,
                                  r.Success ? MessageBoxIcon.Information : MessageBoxIcon.Warning));
    }
    [STAThread]
    static void Main()
    {
        Application.EnableVisualStyles();
        Application.SetCompatibleTextRenderingDefault(false);
        Application.Run(new Wizard());
    }
}
}
