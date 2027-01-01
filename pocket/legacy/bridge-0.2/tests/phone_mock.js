// Tests only. Replace WinRT bindings in a local Chromium session, never in the APPX.
(function () {
  var files = {},
    settings = {},
    timer = null,
    tasks = {},
    key = "mailbox-v1.json";
  var ok = function (v) {
    return Promise.resolve(v);
  };
  Promise.prototype.done = function (f, err) {
    this.then(f, err).catch(function (e) {
      window.simulationError = String(e);
    });
  };
  var folder = {
    getFileAsync: function (name) {
      if (!files[name]) return Promise.reject({ number: -2147024894 });
      return ok(files[name]);
    },
    createFileAsync: function (name) {
      if (name === "sync.lock")
        return ok({
          openAsync: function () {
            return ok({ close: function () {} });
          }
        });
      return ok({
        renameAsync: function (dest) {
          files[dest] = this;
          return ok();
        }
      });
    }
  };
  var B = {
    BackgroundTaskRegistration: {
      allTasks: {
        first: function () {
          return { hasCurrent: !!timer, current: { value: timer } };
        }
      }
    },
    BackgroundExecutionManager: {
      requestAccessAsync: function () {
        return ok(2);
      }
    },
    TimeTrigger: function (n, once) {
      if (n !== 1 || once) throw new Error("trigger");
    },
    BackgroundTaskBuilder: function () {
      this.setTrigger = function () {};
      this.register = function () {
        if (this.taskEntryPoint !== "worker.js") throw new Error("entry point");
        timer = {
          name: this.name,
          unregister: function () {
            timer = null;
          }
        };
        return timer;
      };
    }
  };
  window.Windows = {
    ApplicationModel: { Background: B },
    Storage: {
      CreationCollisionOption: {},
      NameCollisionOption: {},
      FileAccessMode: {},
      ApplicationData: { current: { localFolder: folder, localSettings: { values: settings } } },
      FileIO: {
        readTextAsync: function (f) {
          return ok(f.text);
        },
        writeTextAsync: function (f, t) {
          f.text = t;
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
        HttpClient: function () {
          this.close = function () {};
          this.defaultRequestHeaders = {
            tryAppendWithoutValidation: function () {
              return true;
            }
          };
          this.getAsync = function (uri) {
            window.lastUrl = uri.url;
            if (window.offline) return Promise.reject({ number: -2147012889 });
            var cursor = Number(uri.url.split("=")[1]);
            return ok({
              statusCode: 200,
              content: {
                readAsStringAsync: function () {
                  return ok(
                    JSON.stringify({
                      floor: 0,
                      items: window.simulated.filter(function (r) {
                        return r.seq > cursor;
                      }),
                      stream: "a".repeat(24),
                      more: false
                    })
                  );
                }
              }
            });
          };
        }
      }
    }
  };
  window.isRegistered = function () {
    return !!timer;
  };
  window.dataOnDevice = function () {
    return JSON.parse(files[key].text);
  };
})();
