// Compile in the separate Windows Phone Scheduled Task Agent assembly MinuteAgent.
// Both modes rely on the phone OS to start the agent. No foreground loop.
using System;
using System.Net;
using System.Threading.Tasks;
using Microsoft.Phone.Scheduler;

[assembly: System.Reflection.AssemblyVersion("1.0.0.0")]

namespace MinuteAgent
{
    public sealed class ScheduledAgent : ScheduledTaskAgent
    {
        protected override async void OnInvoke(ScheduledTask task)
        {
            string run = task.Name;
            string id = Guid.NewGuid().ToString("N");
            try
            {
                // Flush a local row even if the network never comes up.
                TraceFile.Record(run, "START", id);
                var cfg = TraceFile.ReadSettings();
                if (cfg == null || cfg.Name != run || !(task is PeriodicTask))
                {
                    TraceFile.Record(run, "STALE", id);
                    return;
                }
                try
                {
                    // The SDK exposes the last scheduled instant in local time. Keep it
                    // separate from the time at which this invocation actually began.
                    DateTime planned = task.LastScheduledTime;
                    if (planned > DateTime.MinValue)
                        TraceFile.Record(run, "SCHEDULED", planned.ToUniversalTime().Ticks.ToString(
                            System.Globalization.CultureInfo.InvariantCulture));
                }
                catch (Exception) { /* The scheduler timestamp is optional. */ }
                // Disabled for a natural scheduler test. Never Add/Remove from the agent.
                if (cfg.Developer)
                {
                    try
                    {
                        ScheduledActionService.LaunchForTest(run, TimeSpan.FromSeconds(60));
                        TraceFile.Record(run, "REQUEST", id);
                    }
                    catch (Exception ex)
                    {
                        TraceFile.Record(run, "ARM_ERROR", ex.GetType().Name);
                    }
                }
                if (cfg.Address.Length == 0)
                {
                    TraceFile.Record(run, "LOCAL", id);
                    return;
                }
                string result = await Echo(cfg.Address, run, id);
                TraceFile.Record(run, result, id);
            }
            catch (Exception ex)
            {
                try { TraceFile.Record(run, "ERROR", id + " " + ex.GetType().Name); }
                catch (Exception) { /* No secondary log if isolated storage itself fails. */ }
            }
            finally { NotifyComplete(); }
        }

        private static async Task<string> Echo(string address, string run, string id)
        {
            var pending = new TaskCompletionSource<string>();
            var client = new WebClient();
            client.DownloadStringCompleted += delegate(object sender, DownloadStringCompletedEventArgs args)
            {
                if (args.Cancelled) pending.TrySetResult("CANCELLED");
                else if (args.Error != null) pending.TrySetResult("NET_" + args.Error.GetType().Name);
                else pending.TrySetResult(args.Result == "ok " + id ? "OK" : "BAD_REPLY");
            };
            client.DownloadStringAsync(new Uri(address + "/pulse/" + run + "/" + id));
            if (await Task.WhenAny(pending.Task, Task.Delay(8000)) == pending.Task)
                return await pending.Task;
            client.CancelAsync();
            return "TIMEOUT";
        }
    }
}
