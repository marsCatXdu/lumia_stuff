using System;
using System.Globalization;
using System.Net;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using System.Windows.Navigation;
using Microsoft.Phone.Controls;
using Microsoft.Phone.Scheduler;
using MinuteAgent;

namespace MinuteProbe
{
    public sealed class MainPage : PhoneApplicationPage
    {
        private readonly TextBox address = new TextBox { MaxLength = 48, FontSize = 27 };
        private readonly TextBlock current = Label("", 22);
        private readonly TextBlock info = Label("", 23);
        private readonly TextBlock report = Label("", 22);
        private readonly Button os = new Button { Content = "Start OS" };
        private readonly Button dev = new Button { Content = "Start dev" };
        private readonly Button stop = new Button { Content = "Stop" };
        private readonly Button send = new Button { Content = "Send timing log" };

        private static TextBlock Label(string text, double size)
        {
            return new TextBlock { Text = text, TextWrapping = TextWrapping.Wrap,
                FontSize = size, Margin = new Thickness(12, 4, 12, 3) };
        }

        private static Grid Pair(Button a, Button b)
        {
            var row = new Grid();
            row.ColumnDefinitions.Add(new ColumnDefinition());
            row.ColumnDefinitions.Add(new ColumnDefinition());
            Grid.SetColumn(b, 1);
            row.Children.Add(a);
            row.Children.Add(b);
            return row;
        }

        public MainPage()
        {
            Application.LoadComponent(this, new Uri("/MinuteProbe;component/MainPage.xaml", UriKind.Relative));
            var panel = new StackPanel { Margin = new Thickness(12, 10, 12, 32) };
            var heading = Label("MINUTE PROBE    /    LUMIA 925", 21);
            heading.Foreground = (Brush)Application.Current.Resources["PhoneAccentBrush"];
            panel.Children.Add(heading);
            panel.Children.Add(Label("background sync", 48));
            panel.Children.Add(Label("PC address   ·   blank for local timing", 22));
            panel.Children.Add(address);
            var refresh = new Button { Content = "Refresh" };
            panel.Children.Add(Pair(os, dev));
            panel.Children.Add(Pair(refresh, stop));
            panel.Children.Add(info);
            panel.Children.Add(current);
            panel.Children.Add(report);
            panel.Children.Add(send);
            panel.Children.Add(Label("OS observes normal scheduling. Dev requests a test launch every 60 s. Send transfers the latest run to the PC address above.", 20));
            Content = new ScrollViewer { Content = panel, VerticalScrollBarVisibility = ScrollBarVisibility.Auto };
            os.Click += delegate { ActionSafe(delegate { Begin(false); }); };
            dev.Click += delegate { ActionSafe(delegate { Begin(true); }); };
            stop.Click += delegate { ActionSafe(Stop); };
            refresh.Click += delegate { ActionSafe(Show); };
            send.Click += delegate { ActionSafe(Send); };
        }

        protected override void OnNavigatedTo(NavigationEventArgs e)
        {
            base.OnNavigatedTo(e);
            ActionSafe(delegate
            {
                var cfg = TraceFile.ReadSettings();
                if (cfg != null && address.Text.Length == 0) address.Text = cfg.Address;
                Show(); // Reading the report never changes the registration.
            });
        }

        private void ActionSafe(Action action)
        {
            try { action(); }
            catch (Exception ex) { info.Text = ex.GetType().Name + "  " + ex.Message; }
        }

        // A private IPv4 address, optionally with port. Never send an inbox or any credentials.
        private string Server()
        {
            string host = address.Text.Trim().TrimEnd('/');
            if (host == "") return "";
            if (host.StartsWith("http://", StringComparison.OrdinalIgnoreCase)) host = host.Substring(7);
            string[] parts = host.Split(':');
            string[] digits = parts[0].Split('.');
            int port = 8765;
            var err = new ArgumentException("Enter a private IPv4 address, e.g. 192.168.1.20");
            if (digits.Length != 4 || parts.Length > 2) throw err;
            int[] octets = new int[4];
            for (int i = 0; i < 4; i++)
                if (!int.TryParse(digits[i], NumberStyles.None, CultureInfo.InvariantCulture, out octets[i]) ||
                    octets[i] > 255 || digits[i].Length > 3) throw err;
            if (parts.Length == 2 && (!int.TryParse(parts[1], out port) || port < 1 || port > 65535)) throw err;
            if (octets[0] != 10 && !(octets[0] == 172 && octets[1] >= 16 && octets[1] <= 31) &&
                !(octets[0] == 192 && octets[1] == 168)) throw err;
            return String.Format(CultureInfo.InvariantCulture, "http://{0}.{1}.{2}.{3}:{4}",
                octets[0], octets[1], octets[2], octets[3], port);
        }

        private void Begin(bool developer)
        {
            string url = Server();
            var old = TraceFile.ReadSettings();
            if (old != null && ScheduledActionService.Find(old.Name) != null)
            {
                info.Text = "Stop the current run before starting another.";
                return;
            }
            var cfg = new Settings { Name = Guid.NewGuid().ToString("N"), Address = url, Developer = developer };
            var task = new PeriodicTask(cfg.Name)
            {
                Description = "Measure background wake times and optional local Wi-Fi requests.",
                ExpirationTime = DateTime.Now.AddDays(2)
            };
            TraceFile.Set(cfg);
            TraceFile.Record(cfg.Name, "BEGIN", (developer ? "DEV" : "OS") + (url == "" ? "_LOCAL" : "_HTTP"));
            try { ScheduledActionService.Add(task); }
            catch (Exception ex)
            {
                TraceFile.Record(cfg.Name, "ADD_ERROR", ex.GetType().Name);
                throw;
            }
            info.Text = "Press Start on the phone, then lock it.";
            if (developer)
            {
                try
                {
                    ScheduledActionService.LaunchForTest(task.Name, TimeSpan.FromSeconds(60));
                    TraceFile.Record(cfg.Name, "REQUEST", "initial");
                }
                catch (Exception ex)
                {
                    TraceFile.Record(cfg.Name, "ARM_ERROR", ex.GetType().Name);
                    info.Text = "Test launch rejected. " + ex.Message;
                }
            }
            Show();
        }

        private void Stop()
        {
            var cfg = TraceFile.ReadSettings();
            if (cfg == null) return;
            var task = ScheduledActionService.Find(cfg.Name) as PeriodicTask;
            if (task != null)
            {
                string reason = task.LastExitReason.ToString();
                ScheduledActionService.Remove(cfg.Name);
                TraceFile.Record(cfg.Name, "STOP", reason);
            }
            else if (!TraceFile.Read(cfg.Name).Contains("\tSTOP\t"))
                TraceFile.Record(cfg.Name, "STOP", "absent");
            info.Text = "Stopped. Send the log before starting a new run.";
            Show();
        }

        private void Show()
        {
            var cfg = TraceFile.ReadSettings();
            send.IsEnabled = stop.IsEnabled = cfg != null;
            if (cfg == null)
            {
                current.Text = "Start OS first. Leave the address blank for a local run.";
                return;
            }
            var task = ScheduledActionService.Find(cfg.Name) as PeriodicTask;
            os.IsEnabled = dev.IsEnabled = task == null;
            string text = (cfg.Developer ? "Developer" : "OS") + "  /  " +
                (cfg.Address == "" ? "local" : cfg.Address) + "  /  " + cfg.Name.Substring(0, 8);
            if (task != null)
                text += "\nScheduled " + task.IsScheduled + "   Exit " + task.LastExitReason +
                        "\nLast scheduled (local) " + task.LastScheduledTime.ToString(CultureInfo.CurrentCulture);
            else text += "\nNo registered task";
            current.Text = text;
            report.Text = TraceFile.Summary(TraceFile.Read(cfg.Name), cfg.Address != "");
        }

        private void Send()
        {
            string url = Server();
            if (url == "") { info.Text = "Enter the PC address first."; return; }
            var cfg = TraceFile.ReadSettings();
            if (cfg == null) return;
            string body = TraceFile.Read(cfg.Name);
            if (body.Length == 0) { info.Text = "No data to send."; return; }
            var sender = new WebClient();
            sender.UploadStringCompleted += delegate(object origin, UploadStringCompletedEventArgs e)
            {
                info.Text = (e.Cancelled || e.Error != null || e.Result != "saved " + cfg.Name)
                    ? "Upload failed. Check PC and Wi-Fi. The local log is intact." : "Saved on the PC.";
                send.IsEnabled = true;
            };
            info.Text = "Sending timing log...";
            sender.UploadStringAsync(new Uri(url + "/log/" + cfg.Name), "POST", body);
            send.IsEnabled = false;
        }
    }
}
