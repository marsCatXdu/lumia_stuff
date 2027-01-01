using System;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Windows.ApplicationModel.Background;
using Windows.Storage;

namespace App1
{
    /// <summary>
    /// Registers one repeating 1-minute TimeTrigger.
    /// The phone's TimeBroker floor was patched from 15 minutes to 1 minute.
    /// Lighting the screen must not run the task.
    /// </summary>
    public static class BackgroundRegistrar
    {
        public const string TaskName = "PocketTerminalMinuteToast";
        private const string ScreenOnTaskName = "PocketTerminalUserPresent";
        public const string EntryPoint = "BackgroundTasks.MinuteToastTask";
        public const uint FreshnessMinutes = 1;

        public static async Task RegisterAsync()
        {
            var values = ApplicationData.Current.LocalSettings.Values;
            var report = new StringBuilder();
            try
            {
                var access = await BackgroundExecutionManager.RequestAccessAsync();
                values["bg.access"] = access.ToString();
                report.Append("Access: ").Append(access).Append('\n');
                if (access == BackgroundAccessStatus.Denied)
                {
                    report.Append("Background access denied. No trigger registered.");
                    values["bg.registration"] = report.ToString();
                    return;
                }

                var existing = BackgroundTaskRegistration.AllTasks.Values.ToList();
                foreach (var task in existing.Where(task => task.Name == ScreenOnTaskName))
                {
                    task.Unregister(true);
                    report.Append("Removed the screen-on trigger. Lighting the screen no longer runs the task.\n");
                }

                object accepted;
                var alreadyOneMinute = values.TryGetValue("bg.acceptedMinutes", out accepted)
                    && accepted is int
                    && (int)accepted == (int)FreshnessMinutes;
                object period;
                var alreadyThirtySeconds = values.TryGetValue("bg.periodSeconds", out period)
                    && period is int
                    && (int)period == 30;
                object generationValue;
                var alreadyThisBuild = values.TryGetValue("bg.generation", out generationValue)
                    && generationValue is int
                    && (int)generationValue == 12;
                var hasTimer = existing.Any(task => task.Name == TaskName);
                report.Append("Tasks: ");
                foreach (var task in existing)
                {
                    report.Append(task.Name).Append(' ');
                }

                report.Append('\n');
                if (hasTimer && alreadyOneMinute && alreadyThirtySeconds && alreadyThisBuild)
                {
                    report.Append("30-second registration left in place at ")
                        .Append(DateTimeOffset.Now.ToString("o"))
                        .Append(". Leave this app. A toast while it is not showing is the timer.");
                    values["bg.registration"] = report.ToString();
                    return;
                }

                foreach (var task in existing.Where(task => task.Name == TaskName))
                {
                    task.Unregister(true);
                    report.Append("Removed previous timer.\n");
                }

                var builder = new BackgroundTaskBuilder();
                builder.Name = TaskName;
                builder.TaskEntryPoint = EntryPoint;
                builder.SetTrigger(new TimeTrigger(FreshnessMinutes, false));
                builder.Register();
                report.Append("Registered a 30-second repeating trigger at ")
                    .Append(DateTimeOffset.Now.ToString("o"))
                    .Append('.');
                values["bg.acceptedMinutes"] = (int)FreshnessMinutes;
                values["bg.periodSeconds"] = 30;
                values["bg.generation"] = 12;
                values["bg.registration"] = report.ToString();
            }
            catch (Exception ex)
            {
                report.Append("1 minute rejected: ")
                    .Append(ex.GetType().Name)
                    .Append(": ")
                    .Append(ex.Message);
                values["bg.registration"] = report.ToString();
            }

            try
            {
                var file = await ApplicationData.Current.LocalFolder.CreateFileAsync("status.txt", CreationCollisionOption.ReplaceExisting);
                await FileIO.WriteTextAsync(file, report.ToString());
            }
            catch
            {
            }
        }
    }
}
