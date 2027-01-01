package org.pocketbridge.sender;

import android.content.ContentValues;
import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import java.util.HashSet;
import java.util.Set;

final class Store extends SQLiteOpenHelper {
  private static Store instance;
  final SharedPreferences prefs;

  static synchronized Store get(Context ctx) {
    if (instance == null) instance = new Store(ctx.getApplicationContext());
    return instance;
  }

  private Store(Context ctx) {
    super(ctx, "outbox.db", null, 1);
    prefs = ctx.getSharedPreferences("private", Context.MODE_PRIVATE);
  }

  public void onCreate(SQLiteDatabase db) {
    db.execSQL(
        "CREATE TABLE queue(n INTEGER PRIMARY KEY AUTOINCREMENT,stamp INTEGER NOT NULL,src TEXT NOT"
            + " NULL,body TEXT NOT NULL)");
    db.execSQL("CREATE TABLE seen(k TEXT PRIMARY KEY,stamp INTEGER NOT NULL)");
  }

  public void onUpgrade(SQLiteDatabase db, int a, int b) {
    throw new IllegalStateException("Migration needed");
  }

  Wire credentials() {
    String code = prefs.getString("pair", "");
    return code.isEmpty() ? null : new Wire(code);
  }

  boolean enabled() {
    return prefs.contains("relayProfile") && prefs.getBoolean("on", false);
  }

  Set<String> selected() {
    return new HashSet<>(prefs.getStringSet("apps", new HashSet<String>()));
  }

  boolean allowed(String src) {
    return enabled() && (src.equals("@sample") || selected().contains(src));
  }

  synchronized void select(String src, boolean use) {
    Set<String> s = selected();
    if (use) s.add(src);
    else s.remove(src);
    prefs.edit().putStringSet("apps", s).apply();
    if (!use) getWritableDatabase().delete("queue", "src=?", new String[] {src});
  }

  synchronized void forget() {
    prefs.edit().clear().commit();
    SQLiteDatabase db = getWritableDatabase();
    db.delete("queue", null, null);
    db.delete("seen", null, null);
  }

  void status(String s) {
    prefs.edit().putString("result", s).putLong("statusAt", System.currentTimeMillis()).apply();
  }

  private void expire(SQLiteDatabase db) {
    String[] cutoff = {Long.toString(System.currentTimeMillis() - 86400000L)};
    db.delete("queue", "stamp<?", cutoff);
    db.delete("seen", "stamp<?", cutoff);
  }

  synchronized boolean enqueue(String source, String fingerprint, String json, String expectedPair)
      throws Exception {
    Wire w = credentials();
    if (w == null || !w.code.equals(expectedPair) || !allowed(source)) return false;
    SQLiteDatabase db = getWritableDatabase();
    db.beginTransaction();
    try {
      expire(db);
      ContentValues v = new ContentValues();
      v.put("k", fingerprint);
      v.put("stamp", System.currentTimeMillis());
      if (db.insertWithOnConflict("seen", null, v, SQLiteDatabase.CONFLICT_IGNORE) == -1)
        return false;
      v.remove("k");
      v.put("src", source);
      v.put("body", w.seal(json));
      db.insertOrThrow("queue", null, v);
      db.execSQL(
          "DELETE FROM queue WHERE n <= (SELECT n FROM queue ORDER BY n DESC LIMIT 1 OFFSET 1000)");
      db.execSQL(
          "DELETE FROM seen WHERE rowid <= (SELECT rowid FROM seen ORDER BY rowid DESC LIMIT 1"
              + " OFFSET 3000)");
      db.setTransactionSuccessful();
      return true;
    } finally {
      db.endTransaction();
    }
  }

  static final class Pending {
    final long id;
    final String source, body;
    final Wire wire;

    Pending(Cursor c, Wire w) {
      id = c.getLong(0);
      source = c.getString(1);
      body = c.getString(2);
      wire = w;
    }
  }

  synchronized Pending next() {
    SQLiteDatabase db = getWritableDatabase();
    expire(db);
    Wire w = credentials();
    if (!enabled() || w == null) return null;
    try (Cursor c = db.rawQuery("SELECT n,src,body FROM queue ORDER BY n LIMIT 1", null)) {
      return c.moveToFirst() ? new Pending(c, w) : null;
    }
  }

  synchronized int count() {
    try (Cursor c =
        getReadableDatabase()
            .rawQuery(
                "SELECT COUNT(*) FROM queue WHERE stamp>=?",
                new String[] {Long.toString(System.currentTimeMillis() - 86400000L)})) {
      c.moveToFirst();
      return c.getInt(0);
    }
  }

  synchronized void remove(long n) {
    getWritableDatabase().delete("queue", "n=?", new String[] {Long.toString(n)});
  }
}
