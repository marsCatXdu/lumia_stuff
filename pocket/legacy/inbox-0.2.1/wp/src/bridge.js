/* Shared WP8.1 WinRT adapter. All strings from the network stay out of HTML. */
(function (root) {
  "use strict";
  var S = Windows.Storage,
    D = S.ApplicationData.current,
    dir = D.localFolder,
    settings = D.localSettings.values,
    fname = "mailbox-v1.json";
  function reason(error) {
    if (error && error.number) {
      return "Windows error 0x" + (error.number >>> 0).toString(16);
    }
    return (error && error.message) || "Storage operation failed";
  }
  function read(ok, fail) {
    dir.getFileAsync(fname).then(
      function (file) {
        S.FileIO.readTextAsync(file).then(function (text) {
          var state;
          try {
            state = JSON.parse(text);
            if (
              !state ||
              state.version !== 1 ||
              !Array.isArray(state.items) ||
              typeof state.cursor !== "number"
            ) {
              throw new Error();
            }
          } catch (e) {
            fail(new Error("Cannot read the saved inbox."));
            return;
          }
          // Idle polls only write a few status fields. Ignore stale status from any other snapshot.
          try {
            var report = JSON.parse(settings["lastReport"] || "null");
            if (
              report &&
              state.pair &&
              report.stream === state.stream &&
              report.cursor === state.cursor &&
              report.lastAttempt >= state.lastAttempt
            ) {
              state.lastAttempt = report.lastAttempt;
              state.lastBackground = report.lastBackground;
              state.lastOK = report.lastOK;
              state.error = report.error;
            }
          } catch (ignored) {}
          ok(state);
        }, fail);
      },
      function (e) {
        if (e.number >>> 0 === 0x80070002) {
          ok(Feed.fresh());
        } else {
          fail(e);
        }
      }
    );
  }
  // An exclusive OS file handle serializes foreground refresh, changes and timer callbacks.
  // The lock is released automatically if the OS terminates a task.
  function change(action, done) {
    var handle = null,
      finished = false;
    function finish(e, state, count) {
      if (finished) {
        return;
      }
      finished = true;
      if (handle) {
        try {
          handle.close();
        } catch (ignored) {}
      }
      done(e, state, count || 0);
    }
    function save(state, count) {
      var text = JSON.stringify(state);
      dir
        .createFileAsync("mailbox.tmp", S.CreationCollisionOption.replaceExisting)
        .then(function (temp) {
          return S.FileIO.writeTextAsync(temp, text).then(function () {
            return temp.renameAsync(fname, S.NameCollisionOption.replaceExisting);
          });
        })
        .then(function () {
          try {
            settings["lastReport"] = "";
          } catch (ignored) {}
          finish(null, state, count);
        }, finish);
    }
    dir
      .createFileAsync("sync.lock", S.CreationCollisionOption.openIfExists)
      .then(function (file) {
        return file.openAsync(S.FileAccessMode.readWrite);
      })
      .then(
        function (stream) {
          handle = stream;
          read(function (state) {
            try {
              action(state, save, finish);
            } catch (e) {
              finish(e);
            }
          }, finish);
        },
        function () {
          finish(new Error("Inbox busy or storage unavailable. Try again."));
        }
      );
  }
  function request(pair, cursor, cb) {
    var http = Windows.Web.Http,
      filter,
      client,
      op,
      timer,
      called = false;
    function end(err, page) {
      if (called) {
        return;
      }
      called = true;
      clearTimeout(timer);
      if (client) {
        try {
          client.close();
        } catch (ignored) {}
      }
      cb(err, page);
    }
    function network(e) {
      end(
        new Error(
          "HTTPS failed. Check network, clock and certificate. " +
            (e && e.number ? "0x" + (e.number >>> 0).toString(16) : "")
        )
      );
    }
    try {
      filter = new http.Filters.HttpBaseProtocolFilter();
      filter.allowAutoRedirect = false;
      if ("allowUI" in filter) {
        filter.allowUI = false;
      }
      client = new http.HttpClient(filter);
      if (
        !client.defaultRequestHeaders.tryAppendWithoutValidation(
          "Authorization",
          "Bearer " + pair.token
        )
      ) {
        end(new Error("Request authorization unavailable."));
        return;
      }
      client.defaultRequestHeaders.tryAppendWithoutValidation("Cache-Control", "no-cache, no-store");
      timer = setTimeout(function () {
        end(new Error("Request timed out. Will retry."));
        try {
          op.cancel();
        } catch (ignored) {}
      }, 11000);
      op = client.getAsync(
        new Windows.Foundation.Uri("https://" + pair.host + "/v1/events?after=" + cursor)
      );
      op.then(function (r) {
        if (called) {
          return;
        }
        if (r.statusCode !== 200) {
          end(
            new Error(
              r.statusCode === 401
                ? "Read code rejected."
                : r.statusCode === 409
                  ? "Relay data was reset. Check the server."
                  : "HTTP " + r.statusCode
            )
          );
          return;
        }
        r.content.readAsStringAsync().then(function (text) {
          var data;
          try {
            if (text.length > 400000) {
              throw new Error();
            }
            data = JSON.parse(text);
          } catch (bad) {
            end(new Error("Invalid relay response."));
            return;
          }
          end(null, data);
        }, network);
      }, network);
    } catch (e) {
      network(e);
    }
  }
  function poll(background, done) {
    var newest;
    function remember(message) {
      newest = message;
    }
    change(function (s, save, finish) {
      if (!s.pair) {
        finish(new Error("Pair this phone first."));
        return;
      }
      var pair = Feed.parse(s.pair),
        prior = s.cursor,
        stream = s.stream,
        more = s.more;
      s.lastAttempt = Date.now();
      if (background) {
        s.lastBackground = s.lastAttempt;
      }
      request(pair, s.cursor, function (err, page) {
        var count = 0;
        try {
          if (err) {
            throw err;
          }
          count = Feed.merge(s, page, Feed.decryptor(pair), background ? remember : null);
          s.lastOK = Date.now();
          s.error = "";
        } catch (failure) {
          s.error = reason(failure);
        }
        if (prior === s.cursor && stream === s.stream && more === s.more) {
          try {
            settings["lastReport"] = JSON.stringify({
              stream: s.stream,
              cursor: s.cursor,
              lastOK: s.lastOK,
              lastAttempt: s.lastAttempt,
              lastBackground: s.lastBackground,
              error: s.error
            });
          } catch (statusError) {
            save(s, count);
            return;
          }
          finish(null, s, count);
        } else {
          save(s, count);
        }
      });
    }, function (err, state, count) {
      // Only a completed write may produce a preview.
      done(err, state, count, !err && state && !state.error && count ? newest : null);
    });
  }
  function clean(value) {
    // Keep valid surrogate pairs. Strip invalid XML characters and fold line breaks.
    return value
      .replace(/[\ud800-\udbff][\udc00-\udfff]|[\ud800-\udfff]/g, function (s) {
        return s.length === 2 ? s : "";
      })
      .replace(/[\u202a-\u202e\u2066-\u2069]/g, "")
      .replace(/[\s\u0000-\u001f\u007f-\u009f\ufffe\uffff]+/g, " ")
      .trim();
  }
  function clip(text, limit) {
    if (text.length <= limit) {
      return text;
    }
    return text.slice(0, limit - 1).replace(/[\ud800-\udbff]$/, "").trim() + "…";
  }
  function notice(count, message) {
    if (!count || settings["quiet"] === "yes") {
      return;
    }
    var heading = "Pocket Inbox",
      detail = count + (count === 1 ? " new notification" : " new notifications"),
      source, title, body;
    if (message && settings["countOnly"] !== "yes") {
      source = clean(message.app) || clean(message.package) || heading;
      title = clean(message.title);
      body = clean(message.body);
      if (title || body) {
        heading = title && body && title !== body && title !== source
          ? title + " · " + source
          : source;
        if (count > 1) {
          heading = count + " new · " + heading;
        }
        detail = body || title;
      }
    }
    var n = Windows.UI.Notifications,
      doc = n.ToastNotificationManager.getTemplateContent(n.ToastTemplateType.toastText02),
      text = doc.getElementsByTagName("text");
    text.item(0).appendChild(doc.createTextNode(clip(heading, 64)));
    text.item(1).appendChild(doc.createTextNode(clip(detail, 160)));
    n.ToastNotificationManager.createToastNotifier().show(new n.ToastNotification(doc));
  }
  root.Bridge = {
    read: read,
    change: change,
    poll: poll,
    notice: notice,
    reason: reason,
    settings: settings
  };
})(this);
