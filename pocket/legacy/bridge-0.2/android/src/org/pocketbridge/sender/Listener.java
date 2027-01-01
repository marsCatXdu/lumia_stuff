package org.pocketbridge.sender;

import android.app.Notification;
import android.content.Context;
import android.content.pm.PackageManager;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import org.json.JSONObject;

public final class Listener extends NotificationListenerService {
  static final ExecutorService capture = Executors.newSingleThreadExecutor();

  public void onListenerConnected() {
    Delivery.kick(this);
  }

  private static String text(CharSequence v, int n) {
    if (v == null) return "";
    String t = v.toString().trim();
    if (t.length() <= n) return t;
    if (Character.isHighSurrogate(t.charAt(n - 1))) n--;
    return t.substring(0, n) + "…";
  }

  private static String body(Bundle b) {
    String s = text(b.getCharSequence(Notification.EXTRA_BIG_TEXT), 1200);
    if (s.isEmpty()) s = text(b.getCharSequence(Notification.EXTRA_TEXT), 1200);
    if (s.isEmpty()) {
      CharSequence[] lines = b.getCharSequenceArray(Notification.EXTRA_TEXT_LINES);
      if (lines != null && lines.length > 0) s = text(lines[lines.length - 1], 1200);
    }
    return s;
  }

  @Override
  public void onNotificationPosted(StatusBarNotification sbn) {
    Context app = getApplicationContext();
    Store st = Store.get(app);
    String src = sbn.getPackageName();
    if (src.equals(getPackageName()) || !st.allowed(src) || sbn.isOngoing()) return;
    Notification n = sbn.getNotification();
    if (n == null
        || n.extras == null
        || (n.flags & Notification.FLAG_GROUP_SUMMARY) != 0
        || n.visibility == Notification.VISIBILITY_SECRET) return;
    try {
      String title = text(n.extras.getCharSequence(Notification.EXTRA_TITLE), 200);
      String body = body(n.extras);
      if (title.isEmpty() && body.isEmpty()) return;
      String origin = sbn.getKey();
      long at = sbn.getPostTime();
      String pair = st.prefs.getString("pair", "");
      capture.execute(
          () -> {
            String label = src;
            try {
              PackageManager pm = app.getPackageManager();
              label = text(pm.getApplicationLabel(pm.getApplicationInfo(src, 0)), 80);
            } catch (Exception ignored) {
            }
            send(app, src, label, origin, at, title, body, pair);
          });
    } catch (RuntimeException malformed) {
      st.status("Skipped a malformed notification");
    }
  }

  static void send(
      Context app,
      String src,
      String label,
      String origin,
      long at,
      String title,
      String body,
      String pair) {
    Store st = Store.get(app);
    try {
      JSONObject event =
          new JSONObject()
              .put("package", src)
              .put("app", text(label, 80))
              .put("title", title)
              .put("body", body)
              .put("at", at);
      while (event.toString().getBytes("UTF-8").length > 8100 && body.length() > 32) {
        body = text(body, body.length() - 30);
        event.put("body", body);
      }
      if (st.enqueue(
          src, Wire.fingerprint(origin + "\n" + at + "\n" + event), event.toString(), pair))
        Delivery.kick(app);
    } catch (Exception failure) {
      st.status("Could not save event");
    }
  }
}
