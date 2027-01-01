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

const settings = {};
let file = JSON.stringify(feed.fresh(data.code)),
  locked = false,
  notices = 0;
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
            getTemplateContent() {
              return {
                getElementsByTagName() {
                  return { item: () => ({ appendChild() {} }) };
                },
                createTextNode(t) {
                  return t;
                }
              };
            },
            createToastNotifier() {
              return {
                show() {
                  notices++;
                }
              };
            }
          },
          ToastTemplateType: {},
          ToastNotification: function () {}
        }
      }
    },
    close: finish
  });
  c.importScripts = (...names) => names.forEach((n) => run(c, n));
  run(c, "worker.js");
  await completed;
  assert.equal(locked, false);
  return task.succeeded;
}
(async () => {
  assert.equal(await poll(page, 200, true), false);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.equal(notices, 0);
  assert.equal(await poll(page, 401), true);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.match(JSON.parse(settings.lastReport).error, /rejected/);
  await poll(bad);
  assert.equal(JSON.parse(file).cursor, 0);
  assert.equal(notices, 0);
  for (const [n, p] of data.pages.entries()) {
    assert(await poll(p));
    const state = JSON.parse(file);
    assert.equal(state.error, "");
    assert.equal(state.cursor, n === 0 ? 32 : 35);
    assert.equal(state.items.length, state.cursor);
    assert.equal(notices, n === 0 ? 1 : 2);
  }
  const beforeEmpty = file;
  assert(await poll(data.pages[2], 200, true));
  assert.equal(beforeEmpty, file);
  assert(JSON.parse(settings.lastReport).lastBackground > 0);
  const received = JSON.parse(file).items.map(open).reverse();
  assert.deepEqual(JSON.parse(JSON.stringify(received)), data.expected);
  assert(!file.includes("Hello"));
  console.log(
    "PASS: 35 Java messages, paginated relay, APPX worker, Unicode, expiry, dedup, bounded history, failed commit and auth, two batched toasts."
  );
})().catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
