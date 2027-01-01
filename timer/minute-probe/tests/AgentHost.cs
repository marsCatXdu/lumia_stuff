// Desktop adapter. Invokes the real agent code. No OS scheduling is simulated.
using System;
using System.Net;
using System.Threading;
using System.Collections.Generic;
using MinuteAgent;
using Microsoft.Phone.Scheduler;

namespace Microsoft.Phone.Scheduler
{
    public class ScheduledTask
    {
        public string Name;
        public DateTime LastScheduledTime = DateTime.Now;
    }
    public sealed class PeriodicTask : ScheduledTask {}
    public abstract class ScheduledTaskAgent
    {
        public int Finishes;
        public ManualResetEvent Done = new ManualResetEvent(false);
        protected abstract void OnInvoke(ScheduledTask t);
        public void Invoke(ScheduledTask t) { OnInvoke(t); }
        protected void NotifyComplete() { Interlocked.Increment(ref Finishes); Done.Set(); }
    }
    public static class ScheduledActionService
    {
        public static int Calls;
        public static bool Reject;
        public static void LaunchForTest(string name, TimeSpan delay)
        {
            if (delay.TotalSeconds != 60) throw new ArgumentException("wrong interval");
            Calls++;
            if (Reject) throw new InvalidOperationException("rejected");
        }
    }
}

public static class TestHost
{
    static void Require(bool ok, string message)
    {
        if (!ok) throw new Exception(message);
    }

    public static void Main(string[] args)
    {
        string server = args[0], scenario = args[1], expected = args[2];
        var cfg = new Settings { Name = Guid.NewGuid().ToString("N"), Developer = scenario.StartsWith("dev"),
            Address = scenario.Contains("local") ? "" : server };
        TraceFile.Set(cfg);
        var read = TraceFile.ReadSettings();
        Require(cfg.Name == read.Name && cfg.Developer == read.Developer && cfg.Address == read.Address, "settings");
        TraceFile.Record(cfg.Name, "BEGIN", (cfg.Developer ? "DEV" : "OS") + (cfg.Address == "" ? "_LOCAL" : "_HTTP"));
        ScheduledActionService.Reject = scenario.Contains("reject");
        string name = scenario == "stale" ? Guid.NewGuid().ToString("N") : cfg.Name;
        var agent = new ScheduledAgent();
        agent.Invoke(new PeriodicTask { Name = name });
        Require(agent.Done.WaitOne(14000), "agent did not finish");
        Thread.Sleep(150);
        Require(agent.Finishes == 1, "wrong completion count");
        Require(ScheduledActionService.Calls == (cfg.Developer ? 1 : 0), "unexpected rearming");
        TraceFile.Record(name, "STOP", "test");
        string rows = TraceFile.Read(name);
        Require(rows.Contains("\tSTART\t") && rows.Contains("\t" + expected + "\t"), rows);
        Require(rows.Contains("\tARM_ERROR\t") == ScheduledActionService.Reject, "launch error");
        if (scenario != "stale")
        {
            string report = TraceFile.Summary(rows, cfg.Address != "");
            Require(report.Contains("Starts  1"), report);
            if (scenario == "os-http")
            {
                var wc = new WebClient();
                Require(wc.UploadString(server + "/log/" + name, "POST", rows) == "saved " + name, "log upload");
            }
        }
        Console.WriteLine("PASS " + scenario + " -> " + expected);
    }
}
