using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.IsolatedStorage;
using System.Text;
using System.Threading;

namespace MinuteAgent
{
    public sealed class Settings
    {
        public string Name;
        public string Address;
        public bool Developer;
    }

    public static class TraceFile
    {
        private const string Config = "minute-probe.cfg";
        private const string Guard = "MinuteProbe_1BEE8AB1BA344C9797E0A63AD32556D0";
        private static readonly CultureInfo Inv = CultureInfo.InvariantCulture;

        private static T Locked<T>(Func<IsolatedStorageFile, T> use)
        {
            using (var mutex = new Mutex(false, Guard))
            {
                bool acquired = false;
                try
                {
                    try { acquired = mutex.WaitOne(1500); }
                    catch (AbandonedMutexException) { acquired = true; }
                    if (!acquired) throw new IOException("Trace file busy");
#if HOST_TEST
                    using (var store = IsolatedStorageFile.GetUserStoreForAssembly())
#else
                    using (var store = IsolatedStorageFile.GetUserStoreForApplication())
#endif
                        return use(store);
                }
                finally { if (acquired) mutex.ReleaseMutex(); }
            }
        }

        public static void Set(Settings cfg)
        {
            Locked<int>(delegate(IsolatedStorageFile store)
            {
                using (var writer = new StreamWriter(store.OpenFile(Config, FileMode.Create, FileAccess.Write)))
                {
                    writer.WriteLine(cfg.Name);
                    writer.WriteLine(cfg.Developer ? "DEV" : "OS");
                    writer.WriteLine(cfg.Address);
                }
                return 0;
            });
        }

        public static Settings ReadSettings()
        {
            return Locked<Settings>(delegate(IsolatedStorageFile store)
            {
                if (!store.FileExists(Config)) return null;
                using (var reader = new StreamReader(store.OpenFile(Config, FileMode.Open, FileAccess.Read)))
                {
                    string name = reader.ReadLine();
                    string mode = reader.ReadLine();
                    string address = reader.ReadLine();
                    Guid g;
                    if (name == null || !Guid.TryParse(name, out g) || name != g.ToString("N") ||
                        (mode != "DEV" && mode != "OS") || address == null)
                        throw new IOException("Incomplete probe settings");
                    return new Settings { Name = name, Developer = mode == "DEV", Address = address };
                }
            });
        }

        public static void Record(string name, string kind, string detail)
        {
            long stamp = DateTime.UtcNow.Ticks;
            uint tick = unchecked((uint)Environment.TickCount);
            Locked<int>(delegate(IsolatedStorageFile store)
            {
                using (var stream = store.OpenFile("probe-" + name + ".tsv", FileMode.OpenOrCreate, FileAccess.Write))
                {
                    stream.Seek(0, SeekOrigin.End);
                    using (var writer = new StreamWriter(stream))
                        writer.WriteLine(stamp.ToString(Inv) + "\t" + kind + "\t" + detail + "\t" + tick.ToString(Inv));
                }
                return 0;
            });
        }

        public static string Read(string name)
        {
            return Locked<string>(delegate(IsolatedStorageFile store)
            {
                string file = "probe-" + name + ".tsv";
                if (!store.FileExists(file)) return "";
                using (var reader = new StreamReader(store.OpenFile(file, FileMode.Open, FileAccess.Read)))
                    return reader.ReadToEnd();
            });
        }

        private static string Seconds(long delta)
        {
            return (delta / (double)TimeSpan.TicksPerSecond).ToString("0.0", Inv);
        }

        private static string Series(string title, List<long> stamps, long begin, long end)
        {
            var b = new StringBuilder(title + "  " + stamps.Count + "\n");
            if (stamps.Count == 0) return b + "No samples\n";
            b.Append("First +" + Seconds(stamps[0] - begin) + " s   tail " +
                Seconds(end - stamps[stamps.Count - 1]) + " s\n");
            if (stamps.Count > 1)
            {
                var gaps = new List<long>();
                int longGaps = 0;
                for (int n = 1; n < stamps.Count; n++)
                {
                    long dt = stamps[n] - stamps[n - 1];
                    if (dt > 90 * TimeSpan.TicksPerSecond) longGaps++;
                    gaps.Add(dt);
                }
                gaps.Sort();
                int size = gaps.Count;
                b.Append("p50 / p95 / max (s)\n" + Seconds(gaps[(size - 1) / 2]) + " / " +
                    Seconds(gaps[(int)Math.Ceiling(size * .95) - 1]) + " / " + Seconds(gaps[size - 1]) +
                    "   >90 s: " + longGaps + "\n");
            }
            return b.ToString();
        }

        public static string Summary(string rows, bool network)
        {
            long begin = 0, end = DateTime.UtcNow.Ticks, last = 0;
            bool badTime = false;
            var starts = new List<long>();
            var completed = new List<long>();
            var lines = new Queue<string>();
            int armErrors = 0;
            foreach (string row in rows.Split('\n'))
            {
                string[] cells = row.TrimEnd('\r').Split('\t');
                long ts;
                if (cells.Length < 3 || !long.TryParse(cells[0], out ts)) continue;
                if (ts < last) badTime = true;
                last = ts;
                if (cells[1] == "BEGIN") begin = ts;
                if (cells[1] == "START") starts.Add(ts);
                if (cells[1] == (network ? "OK" : "LOCAL")) completed.Add(ts);
                if (cells[1] == "ARM_ERROR") armErrors++;
                string detail = cells[2];
                if (detail.Length == 32) detail = detail.Substring(0, 8);
                lines.Enqueue(new DateTime(ts, DateTimeKind.Utc).ToString("HH:mm:ss", Inv) +
                    "  " + cells[1] + "  " + detail);
                if (lines.Count > 20) lines.Dequeue();
                if (cells[1] == "STOP") { end = ts; break; }
            }
            if (begin == 0) return "No BEGIN row.";
            var output = new StringBuilder();
            if (badTime || end < last) output.Append("Clock/order changed. Repeat test.\n");
            output.Append("Window " + Seconds(end - begin) + " s\n");
            output.Append(Series("Starts", starts, begin, end));
            output.Append(Series(network ? "OK" : "Local done", completed, begin, end));
            if (armErrors > 0) output.Append("Re-arm errors " + armErrors + "\n");
            output.Append("\nRecent events (UTC)\n");
            foreach (string line in lines) output.AppendLine(line);
            return output.ToString();
        }
    }
}
