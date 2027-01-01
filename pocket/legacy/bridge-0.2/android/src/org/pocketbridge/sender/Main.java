package org.pocketbridge.sender;

import android.app.Activity;
import android.app.AlertDialog;
import android.app.NotificationManager;
import android.content.*;
import android.content.pm.*;
import android.graphics.Typeface;
import android.os.*;
import android.provider.Settings;
import android.text.*;
import android.view.*;
import android.widget.*;
import java.io.InputStream;
import java.text.DateFormat;
import java.util.*;

public final class Main extends Activity {
  private Store st;
  private LinearLayout panel;
  private TextView status, access, total;
  private boolean visible;
  private int page;
  private final Handler handler = new Handler(Looper.getMainLooper());
  private static final int FG = 0xfff4faf8,
      ACCENT = 0xff79e5c5,
      GREY = 0xffadc2c1,
      BASE = 0xff0d151a;
  private final Runnable tick =
      new Runnable() {
        public void run() {
          if (visible) {
            update();
            handler.postDelayed(this, 3000);
          }
        }
      };

  int dp(int n) {
    return (int) (n * getResources().getDisplayMetrics().density + 0.5f);
  }

  private void add(View v, int top) {
    LinearLayout.LayoutParams params = new LinearLayout.LayoutParams(-1, -2);
    params.topMargin = dp(top);
    panel.addView(v, params);
  }

  private TextView label(String text, int size, int color, int top) {
    TextView v = new TextView(this);
    v.setText(text);
    v.setTextColor(color);
    v.setTextSize(size);
    v.setLineSpacing(0, 1.08f);
    add(v, top);
    return v;
  }

  private void action(String text, boolean solid, View.OnClickListener click) {
    Button b = new Button(this);
    b.setAllCaps(false);
    b.setTextSize(16);
    b.setText(text);
    b.setTextColor(solid ? BASE : FG);
    b.setBackgroundTintList(
        android.content.res.ColorStateList.valueOf(solid ? ACCENT : 0xff24363b));
    b.setOnClickListener(click);
    add(b, 5);
  }

  private boolean granted() {
    NotificationManager n = getSystemService(NotificationManager.class);
    if (Build.VERSION.SDK_INT >= 27)
      return n.isNotificationListenerAccessGranted(new ComponentName(this, Listener.class));
    String list = Settings.Secure.getString(getContentResolver(), "enabled_notification_listeners");
    if (list != null)
      for (String x : list.split(":")) {
        if (new ComponentName(this, Listener.class).equals(ComponentName.unflattenFromString(x)))
          return true;
      }
    return false;
  }

  void update() {
    if (page != 1) return;
    String result = st.prefs.getString("result", "No uploads yet");
    long when = st.prefs.getLong("statusAt", 0);
    status.setText(
        st.count()
            + " queued   ·   "
            + result
            + (when == 0
                ? ""
                : "\n"
                    + DateFormat.getDateTimeInstance(DateFormat.SHORT, DateFormat.SHORT)
                        .format(new Date(when))));
    access.setText(granted() ? "Notification access granted" : "Notification access needed");
    total.setText(st.selected().size() + " apps selected");
  }

  @Override
  public void onCreate(Bundle b) {
    super.onCreate(b);
    getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
    st = Store.get(this);
    home();
  }

  @Override
  public void onResume() {
    super.onResume();
    visible = true;
    handler.removeCallbacks(tick);
    tick.run();
  }

  @Override
  public void onPause() {
    visible = false;
    handler.removeCallbacks(tick);
    super.onPause();
  }

  @Override
  public void onBackPressed() {
    if (page == 2) home();
    else super.onBackPressed();
  }

  private void layout(int n, String title) {
    page = n;
    ScrollView scroll = new ScrollView(this);
    scroll.setBackgroundColor(BASE);
    panel = new LinearLayout(this);
    panel.setOrientation(LinearLayout.VERTICAL);
    panel.setPadding(dp(23), dp(18), dp(23), dp(34));
    scroll.addView(panel);
    if (Build.VERSION.SDK_INT >= 35) {
      scroll.setOnApplyWindowInsetsListener(
          (v, ins) -> {
            v.setPadding(
                ins.getSystemWindowInsetLeft(),
                ins.getSystemWindowInsetTop(),
                ins.getSystemWindowInsetRight(),
                ins.getSystemWindowInsetBottom());
            return ins;
          });
    }
    setContentView(scroll);
    label("POCKET BRIDGE", 13, ACCENT, 3).setLetterSpacing(0.12f);
    label(title, 36, FG, 9).setTypeface(Typeface.create("sans-serif-light", Typeface.NORMAL));
  }

  private static final int LOAD_RELAY = 925;

  private void loadFile(View ignored) {
    Intent choose = new Intent(Intent.ACTION_OPEN_DOCUMENT);
    choose.addCategory(Intent.CATEGORY_OPENABLE);
    choose.setType("*/*");
    try {
      startActivityForResult(choose, LOAD_RELAY);
    } catch (ActivityNotFoundException e) {
      Toast.makeText(this, "No system document picker available", Toast.LENGTH_LONG).show();
    }
  }

  @Override
  protected void onActivityResult(int request, int result, Intent intent) {
    super.onActivityResult(request, result, intent);
    if (request != LOAD_RELAY || result != RESULT_OK || intent == null || intent.getData() == null)
      return;
    if (!"content".equals(intent.getData().getScheme())) return;
    Listener.capture.execute(
        () -> {
          try (InputStream stream = getContentResolver().openInputStream(intent.getData())) {
            RelayTarget target = RelayTarget.read(stream);
            runOnUiThread(() -> confirmTarget(target));
          } catch (Exception bad) {
            runOnUiThread(
                () ->
                    Toast.makeText(this, "Check relay.txt and the phone clock.", Toast.LENGTH_LONG)
                        .show());
          }
        });
  }

  private void confirmTarget(RelayTarget target) {
    if (isFinishing() || isDestroyed()) return;
    Wire current = st.credentials();
    if (current != null && !current.ip.equals(target.ip)) {
      Toast.makeText(this, "This file belongs to a different IP.", Toast.LENGTH_LONG).show();
      return;
    }
    new AlertDialog.Builder(this)
        .setTitle("Trust " + target.host + "?")
        .setMessage(
            "Check this root SHA-256 against details.txt on your computer. Only Pocket Bridge will"
                + " trust it.\n\n"
                + target.fingerprint)
        .setNegativeButton("Cancel", null)
        .setPositiveButton(
            "Trust this relay",
            (d, i) -> {
              // A certificate change never silently resumes transmission.
              Delivery.cancel(this);
              st.prefs
                  .edit()
                  .putString("relayProfile", target.profile)
                  .putBoolean("on", false)
                  .remove("result")
                  .remove("statusAt")
                  .apply();
              home();
            })
        .show();
  }

  private void home() {
    RelayTarget parsed = null;
    try {
      parsed = new RelayTarget(st.prefs.getString("relayProfile", ""));
    } catch (Exception bad) {
      layout(0, "Connect Android");
      label(
          "Select relay.txt from your PC. Check the address and certificate before pairing.",
          17,
          GREY,
          18);
      action("Import relay.txt", true, this::loadFile);
      return;
    }
    final RelayTarget target = parsed;
    if (st.credentials() == null) {
      layout(0, "Connect Android");
      label(target.host, 16, ACCENT, 4);
      label("Enter the Android line from pair.py. The Lumia uses a separate code.", 17, GREY, 18);
      EditText field = new EditText(this);
      field.setHint("a/…");
      field.setSingleLine(true);
      field.setInputType(
          InputType.TYPE_CLASS_TEXT
              | InputType.TYPE_TEXT_VARIATION_PASSWORD
              | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
      field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
      add(field, 16);
      action(
          "Save connection",
          true,
          v -> {
            try {
              Wire w = new Wire(field.getText().toString());
              if (!w.ip.equals(target.ip)) {
                field.setError("This Android code belongs to another IP.");
                return;
              }
              st.prefs.edit().putString("pair", w.code).apply();
              field.setText("");
              home();
            } catch (IllegalArgumentException e) {
              field.setError("Check the complete Android code, including its last eight digits.");
            }
          });
      action("Import another relay.txt", false, this::loadFile);
      label(
          "Forwarding stays off until you choose apps, grant notification access and switch it on."
              + " Notification text can include private messages and codes.",
          15,
          GREY,
          24);
      return;
    }
    layout(1, "Forwarding");
    label(target.host, 16, GREY, 2);
    Switch sw = new Switch(this);
    sw.setTextSize(21);
    sw.setTextColor(FG);
    sw.setMinHeight(dp(55));
    sw.setChecked(st.enabled());
    sw.setText(sw.isChecked() ? "Sending selected apps" : "Paused");
    sw.setOnCheckedChangeListener(
        (b, on) -> {
          st.prefs.edit().putBoolean("on", on).apply();
          sw.setText(on ? "Sending selected apps" : "Paused");
          if (on) Delivery.kick(this);
          else Delivery.cancel(this);
          update();
        });
    add(sw, 14);
    status = label("", 15, ACCENT, 2);
    total = label("", 17, FG, 25);
    action("Choose apps", true, v -> choose());
    access = label("", 17, FG, 15);
    action(
        "Open notification access",
        false,
        v -> {
          try {
            startActivity(new Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS));
          } catch (ActivityNotFoundException e) {
            startActivity(new Intent(Settings.ACTION_SETTINGS));
          }
        });
    label(
        "The system grants broad access. Only new posts from the apps you select are forwarded."
            + " Leave sensitive apps unselected.",
        15,
        GREY,
        6);
    action(
        "Send a sample",
        false,
        v -> {
          if (!st.enabled()) {
            Toast.makeText(this, "Turn forwarding on first", Toast.LENGTH_SHORT).show();
            return;
          }
          Context ctx = getApplicationContext();
          String pair = st.credentials().code;
          Listener.capture.execute(
              () ->
                  Listener.send(
                      ctx,
                      "@sample",
                      "Pocket Bridge",
                      "sample",
                      System.currentTimeMillis(),
                      "Connected",
                      "Your Android phone sent this message.",
                      pair));
          Toast.makeText(this, "Adding sample to the outbox", Toast.LENGTH_SHORT).show();
        });
    action(
        "Retry queued messages",
        false,
        v -> {
          if (st.enabled()) Delivery.kick(this);
          else Toast.makeText(this, "Forwarding is paused", Toast.LENGTH_SHORT).show();
        });
    action("Replace relay.txt", false, this::loadFile);
    action(
        "Forget connection",
        false,
        v ->
            new AlertDialog.Builder(this)
                .setTitle("Forget this relay?")
                .setMessage(
                    "This clears the pairing, selections and unsent items on Android. Revoke"
                        + " notification access separately in Settings.")
                .setNegativeButton("Cancel", null)
                .setPositiveButton(
                    "Forget",
                    (d, i) -> {
                      Delivery.cancel(this);
                      st.forget();
                      home();
                    })
                .show());
    update();
  }

  private void choose() {
    layout(2, "Choose apps");
    label(
        "Each selection takes effect immediately. Unselecting an app drops its pending messages.",
        15,
        GREY,
        6);
    action("Done", true, v -> home());
    EditText search = new EditText(this);
    search.setSingleLine(true);
    search.setHint("Filter by app or package");
    add(search, 5);
    PackageManager pm = getPackageManager();
    Map<String, String> labels = new HashMap<>();
    for (String src : st.selected()) labels.put(src, src);
    for (ResolveInfo r :
        pm.queryIntentActivities(
            new Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), 0)) {
      String pkg = r.activityInfo.packageName;
      if (!pkg.equals(getPackageName())) labels.put(pkg, r.loadLabel(pm).toString());
    }
    List<String> order = new ArrayList<>(labels.keySet());
    Set<String> chosen = st.selected();
    Collections.sort(
        order,
        (x, y) ->
            chosen.contains(x) == chosen.contains(y)
                ? labels.get(x).compareToIgnoreCase(labels.get(y))
                : (chosen.contains(x) ? -1 : 1));
    List<CheckBox> boxes = new ArrayList<>();
    for (String pkg : order) {
      CheckBox b = new CheckBox(this);
      b.setText(labels.get(pkg) + "\n" + pkg);
      b.setTextSize(15);
      b.setMinHeight(dp(56));
      b.setTextColor(FG);
      b.setChecked(chosen.contains(pkg));
      b.setOnCheckedChangeListener((button, value) -> st.select(pkg, value));
      add(b, 3);
      boxes.add(b);
    }
    search.addTextChangedListener(
        new TextWatcher() {
          public void beforeTextChanged(CharSequence t, int a, int b, int c) {}

          public void afterTextChanged(Editable s) {
            String q = s.toString().toLowerCase(Locale.ROOT);
            for (CheckBox b : boxes)
              b.setVisibility(
                  b.getText().toString().toLowerCase(Locale.ROOT).contains(q)
                      ? View.VISIBLE
                      : View.GONE);
          }

          public void onTextChanged(CharSequence t, int a, int b, int c) {}
        });
  }
}
