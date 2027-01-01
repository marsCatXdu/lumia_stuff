using System;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using Windows.ApplicationModel.Background;
using Windows.Storage;

namespace App1
{
    /// <summary>
    /// Replaces any previous registration with a repeating 1-minute TimeTrigger.
    /// The phone's TimeBroker floor was patched from 15 minutes to 1 minute.
    /// This build does not fall back to 15 or 30 minutes.
    /// </summary>
    public static class BackgroundRegistrar
    {
        public const string TaskName = "PocketTerminalMinuteToast";
        public const string UserPresentTaskName = "PocketTerminalUserPresent";
        public const string EntryPoint = "BackgroundTasks.MinuteToastTask";
        public const uint FreshnessMinutes = 1;
        private const int RegistrationGeneration = 2;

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

                var existing = BackgroundTaskRegistration.AllTasks.Values.Where(task => task.Name == TaskName || task.Name == UserPresentTaskName).ToList();
                object accepted;
                var alreadyOneMinute = values.TryGetValue("bg.acceptedMinutes", out accepted) && accepted is int && (int)accepted == (int)FreshnessMinutes;
                var hasTimer = existing.Any(task => task.Name == TaskName);
                var hasUserPresent = existing.Any(task => task.Name == UserPresentTaskName);
                object generationValue;
                var sameGeneration = values.TryGetValue("bg.registrationGeneration", out generationValue)
                    && generationValue is int
                    && (int)generationValue == RegistrationGeneration;
                if (hasTimer && hasUserPresent && alreadyOneMinute && sameGeneration)
                {
                    report.Append("1 minute registration left in place at ")
                        .Append(DateTimeOffset.Now.ToString("o"))
                        .Append(". Unplug USB, leave this app, and lock the screen. A toast while it stays locked is the timer.");
                    values["bg.registration"] = report.ToString();
                    return;
                }

                foreach (var task in existing)
                {
                    task.Unregister(true);
                    report.Append("Removed previous registration.\n");
                }

                var builder = new BackgroundTaskBuilder();
                builder.Name = TaskName;
                builder.TaskEntryPoint = EntryPoint;
                builder.SetTrigger(new TimeTrigger(FreshnessMinutes, false));
                builder.Register();
                report.Append("Registered TimeTrigger(")
                    .Append(FreshnessMinutes)
                    .Append(" minute, repeating) at ")
                    .Append(DateTimeOffset.Now.ToString("o"))
                    .Append(".\n");

                try
                {
                    var present = new BackgroundTaskBuilder();
                    present.Name = UserPresentTaskName;
                    present.TaskEntryPoint = EntryPoint;
                    present.SetTrigger(new SystemTrigger(SystemTriggerType.UserPresent, false));
                    present.Register();
                    report.Append("Registered UserPresent. Unlocking the phone also runs the task.\n");
                }
                catch (Exception ex)
                {
                    report.Append("UserPresent rejected: ").Append(ex.GetType().Name).Append(": ").Append(ex.Message).Append('\n');
                }

                report.Append("Unplug USB, leave this app, and lock the screen.");
                values["bg.acceptedMinutes"] = (int)FreshnessMinutes;
                values["bg.registrationGeneration"] = RegistrationGeneration;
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
        }
    }
}
