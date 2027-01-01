using System;
using System.Threading.Tasks;
using Windows.ApplicationModel.Background;
using Windows.Data.Xml.Dom;
using Windows.Storage;
using Windows.UI.Notifications;

namespace BackgroundTasks
{
    /// <summary>
    /// Runs when the OS gives this package a TimeTrigger turn.
    /// The first work is to record that entry time. The toast is next,
    /// before the log file is written, so a blank screen can show the chance immediately.
    /// </summary>
    public sealed class MinuteToastTask : IBackgroundTask
    {
        private const string LogFileName = "background-log.txt";

        public async void Run(IBackgroundTaskInstance taskInstance)
        {
            var deferral = taskInstance.GetDeferral();
            try
            {
                var entered = DateTimeOffset.Now;
                var entryLine = "entry " + entered.ToString("o");
                var count = 0;
                try
                {
                    count = NoticeCounter.Next();
                    ApplicationData.Current.LocalSettings.Values["bg.entryCount"] = count;
                    ApplicationData.Current.LocalSettings.Values["bg.lastEntry"] = entered.ToString("o");
                }
                catch (Exception ex)
                {
                    entryLine += " settings-fail " + ex.GetType().Name + " " + ex.Message;
                }

                string toastLine;
                try
                {
                    ShowToast(entered, count);
                    toastLine = "toast ok " + DateTimeOffset.Now.ToString("o");
                }
                catch (Exception ex)
                {
                    toastLine = "toast fail " + DateTimeOffset.Now.ToString("o") + " " + ex.GetType().Name + " " + ex.Message;
                }

                TryRecordToast(toastLine);
                await AppendLogAsync(entryLine + "\n" + toastLine);
            }
            finally
            {
                deferral.Complete();
            }
        }

        private static void TryRecordToast(string toastLine)
        {
            try
            {
                ApplicationData.Current.LocalSettings.Values["bg.lastToast"] = toastLine;
            }
            catch
            {
            }
        }

        private static void ShowToast(DateTimeOffset entered, int count)
        {
            var xml = ToastNotificationManager.GetTemplateContent(ToastTemplateType.ToastText02);
            var text = xml.GetElementsByTagName("text");
            text[0].AppendChild(xml.CreateTextNode("Notice #" + count.ToString()));
            text[1].AppendChild(xml.CreateTextNode(entered.ToString("HH:mm:ss")));
            Show(new ToastNotification(xml));
            UpdateBadge(count);
            UpdateTile("Notice #" + count.ToString(), entered.ToString("HH:mm:ss"));
        }

        private static void UpdateTile(string title, string line)
        {
            var xml = TileUpdateManager.GetTemplateContent(TileTemplateType.TileSquare150x150Text02);
            var text = xml.GetElementsByTagName("text");
            text[0].AppendChild(xml.CreateTextNode(title));
            text[1].AppendChild(xml.CreateTextNode(line));
            TileUpdateManager.CreateTileUpdaterForApplication().Update(new TileNotification(xml));
        }

        private static void Show(ToastNotification toast)
        {
            try
            {
                ToastNotificationManager.CreateToastNotifier().Show(toast);
            }
            catch (Exception)
            {
                ToastNotificationManager.CreateToastNotifier("App").Show(toast);
            }
        }

        private static void UpdateBadge(int count)
        {
            var xml = BadgeUpdateManager.GetTemplateContent(BadgeTemplateType.BadgeNumber);
            var badge = xml.SelectSingleNode("/badge") as Windows.Data.Xml.Dom.XmlElement;
            if (badge != null)
            {
                badge.SetAttribute("value", count.ToString());
            }

            BadgeUpdateManager.CreateBadgeUpdaterForApplication().Update(new BadgeNotification(xml));
        }

        private static async Task AppendLogAsync(string lines)
        {
            try
            {
                var folder = ApplicationData.Current.LocalFolder;
                var file = await folder.CreateFileAsync(LogFileName, CreationCollisionOption.OpenIfExists);
                await FileIO.AppendTextAsync(file, lines + "\n");
            }
            catch
            {
            }
        }
    }
}
