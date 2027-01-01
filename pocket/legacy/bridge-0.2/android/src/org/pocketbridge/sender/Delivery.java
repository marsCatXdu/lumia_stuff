package org.pocketbridge.sender;

import android.app.job.*;
import android.content.ComponentName;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import java.io.OutputStream;
import java.nio.charset.StandardCharsets;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import javax.net.ssl.HttpsURLConnection;

public final class Delivery extends JobService {
  static final int JOB = 4712;
  static final ExecutorService uploads = Executors.newSingleThreadExecutor();
  private volatile JobParameters active;
  private static final AtomicBoolean immediate = new AtomicBoolean();

  // Persist a fallback job before making an opportunistic immediate request.
  static void kick(Context context) {
    Context app = context.getApplicationContext();
    if (!Store.get(app).enabled()) return;
    JobScheduler js = app.getSystemService(JobScheduler.class);
    if (js.getPendingJob(JOB) == null) {
      JobInfo job =
          new JobInfo.Builder(JOB, new ComponentName(app, Delivery.class))
              .setPersisted(true)
              .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
              .setMinimumLatency(15000)
              .setBackoffCriteria(30000, JobInfo.BACKOFF_POLICY_EXPONENTIAL)
              .build();
      if (js.schedule(job) != JobScheduler.RESULT_SUCCESS)
        Store.get(app).status("Retry scheduling failed");
    }
    // Coalesce bursts so 100 posts offline do not start 100 independent retries.
    if (immediate.compareAndSet(false, true)) {
      uploads.execute(
          () -> {
            try {
              drain(app, null, null);
            } finally {
              immediate.set(false);
            }
          });
    }
  }

  static void cancel(Context app) {
    app.getSystemService(JobScheduler.class).cancel(JOB);
  }

  private static int push(Store.Pending p, RelayTarget target) throws Exception {
    HttpsURLConnection c = target.connect(p.wire.ip);
    try {
      c.setRequestMethod("POST");
      c.setInstanceFollowRedirects(false);
      c.setUseCaches(false);
      c.setConnectTimeout(6000);
      c.setReadTimeout(7000);
      c.setRequestProperty("Authorization", "Bearer " + p.wire.token);
      c.setRequestProperty("Content-Type", "application/json");
      c.setDoOutput(true);
      byte[] bytes = p.body.getBytes(StandardCharsets.US_ASCII);
      c.setFixedLengthStreamingMode(bytes.length);
      try (OutputStream stream = c.getOutputStream()) {
        stream.write(bytes);
      }
      return c.getResponseCode();
    } finally {
      c.disconnect();
    }
  }

  private static boolean drain(Context app, Delivery job, JobParameters params) {
    Store st = Store.get(app);
    try {
      if (!st.enabled()) return false;
      String profile = st.prefs.getString("relayProfile", "");
      RelayTarget target = new RelayTarget(profile);
      for (int i = 0; i < 32 && (job == null || job.active == params); i++) {
        Store.Pending p = st.next();
        if (p == null) return false;
        if (!st.allowed(p.source)) {
          if (!st.enabled()) return false;
          st.remove(p.id);
          continue;
        }
        if (!profile.equals(st.prefs.getString("relayProfile", ""))) return true;
        int code = push(p, target);
        if (code == 200 || code == 201) {
          st.remove(p.id);
          st.status("Delivered to relay");
        } else {
          st.status("HTTP " + code + " · queued");
          return true;
        }
      }
      return st.enabled() && st.count() > 0;
    } catch (javax.net.ssl.SSLException | java.security.cert.CertificateException tls) {
      st.status("TLS failed · queued");
      return true;
    } catch (Exception failure) {
      st.status("Offline or unavailable · queued");
      return true;
    }
  }

  @Override
  public boolean onStartJob(JobParameters p) {
    active = p;
    uploads.execute(
        () -> {
          boolean retry = drain(getApplicationContext(), this, p);
          new Handler(Looper.getMainLooper())
              .post(
                  () -> {
                    if (active == p) {
                      active = null;
                      jobFinished(p, retry && Store.get(this).enabled());
                      if (!retry && Store.get(this).enabled() && Store.get(this).count() > 0)
                        kick(this);
                    }
                  });
        });
    return true;
  }

  @Override
  public boolean onStopJob(JobParameters p) {
    if (active == p) active = null;
    return Store.get(this).enabled();
  }
}
