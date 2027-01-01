// Execute the packaged worker, replacing only the WP OS boundary.
"use strict";
const fs = require("fs"),
  vm = require("vm"),
  assert = require("assert").strict;
const data = JSON.parse(fs.readFileSync(0, "utf8"));
const path = process.argv[2];
const run = (ctx, n) => vm.runInContext(fs.readFileSync(path + "/" + n, "utf8"), ctx, { filename: n });
const ctx = vm.createContext({});
run(ctx, "sjcl.js");
run(ctx, "endpoint.js");
run(ctx, "feed.js");
const feed = ctx.Feed,
  pair = feed.parse(data.code);
assert.throws(() => feed.parse(data.code.slice(0, -1)));
assert.throws(() => feed.parse("a/" + data.code.slice(2)));
const open = feed.decryptor(pair),
  page = data.pages[0];
assert.equal(feed.parse(" " + data.code.toUpperCase() + " ").ip, pair.ip);
assert.deepEqual(JSON.parse(JSON.stringify(open(page.items[0]))), data.expected[0]);
const bad = JSON.parse(JSON.stringify(page));
bad.items[10].box = (bad.items[10].box[0] === "A" ? "B" : "A") + bad.items[10].box.slice(1);
const testState = feed.fresh(data.code);
assert.throws(() => feed.merge(testState, bad, open));
assert.equal(testState.cursor, 0);
assert.equal(testState.items.length, 0);
assert.throws(() => feed.merge(testState, data.pages[1], open));
assert.equal(feed.merge(testState, page, open), 32);
assert.throws(() => feed.merge(testState, page, open));
assert.throws(() => feed.merge(testState, { ...data.pages[1], stream: "other" }, open));
const clipped = feed.fresh(data.code);
for (let i = 1; i <= 205; i++) {
  feed.merge(
    clipped,
    { ...page, items: [{ id: i.toString(16).padStart(32, "0"), seq: i, box: "AA==" }], more: false },
    () => {}
  );
}
assert.equal(clipped.clipped, 5);
assert.equal(clipped.items.length, 200);
assert.equal(clipped.items[0].seq, 205);
assert.equal(clipped.items.at(-1).seq, 6);
const behind = feed.fresh(data.code);
feed.merge(behind, { ...data.pages[1], floor: 32 }, open);
assert.equal(behind.missing, 32);
assert.equal(behind.cursor, 35);
assert.equal(
  feed.merge(behind, { ...data.pages[2], items: [{ ...data.pages[1].items[1], seq: 36 }] }, open),
  0
);
assert.equal(behind.items.length, 3);
assert.equal(behind.cursor, 36);

const settings = {}, banners = [];
let file = JSON.stringify(feed.fresh(data.code)),
  locked = false,
  bridge;
const ok = (val) => Promise.resolve(val);
Promise.prototype.done = function (success, failure) {
  this.then(success, failure).catch((e) => {
    throw e;
  });
};
async function poll(response, status = 200, diskError = false) {
  const task = {};
  const folder = {
    getFileAsync(name) {
      assert.equal(name, "mailbox-v1.json");
      return ok({ value: file });
    },
    createFileAsync(name) {
      if (name === "sync.lock")
        return ok({
          openAsync() {
            if (locked) return Promise.reject(new Error("busy"));
            locked = true;
            return ok({
              close() {
                locked = false;
              }
            });
          }
        });
      assert.equal(name, "mailbox.tmp");
      return ok({
        renameAsync(dest) {
          assert.equal(dest, "mailbox-v1.json");
          assert(locked);
          if (diskError) return Promise.reject(new Error("Disk error"));
          file = this.value;
          return ok();
        }
      });
    }
  };

  let finish;
  const completed = new Promise((r) => {
    finish = r;
  });
  const c = vm.createContext({
    setTimeout,
    clearTimeout,
    Windows: {
      Storage: {
        FileAccessMode: {},
        CreationCollisionOption: {},
        NameCollisionOption: {},
        ApplicationData: { current: { localFolder: folder, localSettings: { values: settings } } },
        FileIO: {
          readTextAsync(f) {
            return ok(f.value);
          },
          writeTextAsync(f, s) {
            f.value = s;
            return ok();
          }
        }
      },
      Foundation: {
        Uri: function (url) {
          this.url = url;
        }
      },
      Web: {
        Http: {
          Filters: { HttpBaseProtocolFilter: function () {} },
          HttpClient: function (filter) {
            assert.equal(filter.allowAutoRedirect, false);
            this.defaultRequestHeaders = {
              tryAppendWithoutValidation(k, v) {
                if (k === "Authorization") assert.equal(v, "Bearer " + pair.token);
                return true;
              }
            };
            this.getAsync = (uri) => {
              assert.equal(
                uri.url,
                "https://" + pair.ip + (data.port && data.port !== 443 ? ":" + data.port : "") + "/v1/events?after=" + JSON.parse(file).cursor
              );
              return ok({
                statusCode: status,
                content: { readAsStringAsync: () => ok(JSON.stringify(response)) }
              });
            };
            this.close = () => {};
          }
        }
      },
      UI: {
        WebUI: { WebUIBackgroundTaskInstance: { current: task } },
        Notifications: {
          ToastNotificationManager: {
            getTemplateContent(template) {
              assert.equal(template, "ToastText02");
              const lines = [];
              return {
                lines,
                getElementsByTagName(tag) {
                  assert.equal(tag, "text");
                  return { item: i => ({ appendChild(node) { lines[i] = node.text; } }) };
                },
                createTextNode(t) {
                  assert.equal(typeof t, "string");
                  return { text: t };
                }
              };
            },
            createToastNotifier() {
              return {
                show(notification) {
                  assert.equal(locked, false);
                  assert.equal(notification.lines.length, 2);
                  banners.push(notification.lines);
                }
              };
            }
          },
          ToastTemplateType: { toastText02: "ToastText02" },
          ToastNotification: function (xml) { this.lines = xml.lines; }
        }
      }
    },
    close: finish
  });
  c.importScripts = (...names) => names.forEach((n) => run(c, n));
  run(c, "worker.js");
  await completed;
  bridge = c.Bridge;
  assert.equal(locked, false);
  return task.succeeded;
}
(async () => {
  assert.equal(await poll(page, 200, true), false);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.equal(banners.length, 0);
  assert.equal(await poll(page, 401), true);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.match(JSON.parse(settings.lastReport).error, /rejected/);
  await poll(bad);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.equal(banners.length, 0);
  for (const [n, p] of data.pages.entries()) {
    assert(await poll(p));
    const state = JSON.parse(file);
    assert.equal(state.error, "");
    assert.equal(state.cursor, n === 0 ? 32 : 35);
    assert.equal(state.items.length, state.cursor);
    assert.equal(banners.length, n === 0 ? 1 : 2);
  }
  const line = "First line <text> & 'quotes' • こんにちは";
  assert.deepEqual(banners, [
    ["32 new · Hello 🌊 你好 31 · Chat", line],
    ["3 new · Hello 🌊 你好 34 · Chat", line]
  ]);
  const beforeEmpty = file;
  assert(await poll(data.pages[2], 200, true));
  assert.equal(beforeEmpty, file);
  assert(JSON.parse(settings.lastReport).lastBackground > 0);
  const received = JSON.parse(file).items.map(open).reverse();
  assert.deepEqual(JSON.parse(JSON.stringify(received)), data.expected);
  assert(!file.includes("Hello"));
  assert(!JSON.stringify(settings).includes("Hello"));
  assert.equal(banners.length, 2);
  file = JSON.stringify(feed.fresh(data.code));
  const runRows = (...indices) => {
    const cursor = JSON.parse(file).cursor;
    return poll({ ...page, more: false, items: indices.map((index, i) =>
      ({ ...page.items[index], seq: cursor + i + 1 })) });
  };
  assert(await runRows(0));
  assert.deepEqual(banners[2], ["Hello 🌊 你好 0 · Chat", line]);
  assert(await runRows(1, 0)); // Duplicate at the end cannot replace a new preview.
  assert.deepEqual(banners[3], ["Hello 🌊 你好 1 · Chat", line]);
  assert(await runRows(0));
  assert.equal(banners.length, 4);
  settings.countOnly = "yes";
  assert(await runRows(2, 3));
  assert.deepEqual(banners[4], ["Pocket Inbox", "2 new notifications"]);
  settings.quiet = "yes";
  assert(await runRows(4));
  assert.equal(banners.length, 5);
  assert.equal(JSON.parse(file).items.length, 5);
  settings.quiet = settings.countOnly = "no";
  function preview(fields, n = 1) {
    const before = banners.length;
    bridge.notice(n, { app: "Signal", package: "org.chat", title: "", body: "", ...fields });
    assert.equal(banners.length, before + 1);
    return banners.at(-1);
  }
  assert.deepEqual(preview({title:"Alex", body:"On my way"}), ["Alex · Signal", "On my way"]);
  assert.deepEqual(preview({title:"Reminder"}), ["Signal", "Reminder"]);
  assert.deepEqual(preview({body:"Text only", app:""}), ["org.chat", "Text only"]);
  assert.deepEqual(preview({title:"Signal", body:"New text"}), ["Signal", "New text"]);
  assert.deepEqual(preview({title:"Ping", body:"Ping"}), ["Signal", "Ping"]);
  assert.deepEqual(preview({}), ["Pocket Inbox", "1 new notification"]);
  assert.deepEqual(preview({title:"\udfff A\u202eB", body:"\u0000 Hello \r\n\t<&> 👋\ufffe"}), ["AB · Signal", "Hello <&> 👋"]);
  const edge = preview({title:"T".repeat(62)+"🌊tail", body:"x".repeat(158)+"🌊more"});
  assert.deepEqual(edge, ["T".repeat(62)+"…", "x".repeat(158)+"…"]);
  assert.equal(preview({body:"x".repeat(160)})[1].length, 160);
  assert(!file.includes("Hello") && !JSON.stringify(settings).includes("Hello"));
  console.log(
    "PASS: 35 Java messages, relay, APPX worker, storage, single and batched previews, duplicate suppression, count-only, quiet, invalid text, safe clipping and failed commits."
  );
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
