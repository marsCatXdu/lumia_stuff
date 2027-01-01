(function () {
  "use strict";
  var name = "PocketBridgeMinute",
    B,
    current,
    messages = [],
    read = {},
    pending,
    unreadOnly = false,
    expanded = "",
    view = "",
    busy = false,
    groups = ["welcome", "inbox", "options"];
  function el(id) {
    return document.getElementById(id);
  }
  function set(id, text) {
    el(id).textContent = text;
  }
  function show(id, on) {
    el(id).className = on ? "" : "hide";
  }
  function screen(id) {
    groups.forEach(function (g) {
      show(g, g === id);
    });
    if (id !== view) {
      window.scrollTo(0, 0);
    }
    view = id;
  }
  function message(text) {
    set("warning", text || "");
  }
  function fail(e) {
    block(false);
    message(Bridge.reason(e));
  }
  function block(value) {
    busy = value;
    ["pair", "sync", "toggle", "yes", "forget", "clear"].forEach(function (id) {
      el(id).disabled = value;
    });
  }
  function registration() {
    var it = B.BackgroundTaskRegistration.allTasks.first(),
      task;
    while (it.hasCurrent) {
      task = it.current.value;
      if (task.name === name) {
        return task;
      }
      it.moveNext();
    }
    return null;
  }
  var observed = null;
  function observe(task) {
    if (!task || observed === task.taskId) {
      return;
    }
    try {
      task.addEventListener("completed", local);
      observed = task.taskId;
    } catch (unsupported) {}
  }
  function start(done) {
    try {
      var existing = registration();
      if (existing) {
        observe(existing);
        done();
        return;
      }
      B.BackgroundExecutionManager.requestAccessAsync().then(function (status) {
        try {
          if (status === 3 || status >= 6) {
            throw new Error("Allow Pocket Inbox under Battery Saver.");
          }
          var builder = new B.BackgroundTaskBuilder();
          builder.name = name;
          builder.taskEntryPoint = "worker.js";
          builder.setTrigger(new B.TimeTrigger(1, false));
          observe(builder.register());
        } catch (e) {
          done(e);
          return;
        }
        done();
      }, done);
    } catch (e) {
      done(e);
    }
  }
  function stamp(t) {
    if (!t) {
      return "never";
    }
    var d = new Date(t);
    return d.toLocaleDateString() + " " + clock(d);
  }
  function pad(n) {
    return (n < 10 ? "0" : "") + n;
  }
  function clock(d) {
    return pad(d.getHours()) + ":" + pad(d.getMinutes());
  }
  function shortTime(t) {
    var d = new Date(t);
    return d.toDateString() === new Date().toDateString()
      ? clock(d)
      : pad(d.getDate()) + "/" + pad(1 + d.getMonth()) + " " + clock(d);
  }
  function child(row, tag, cls, text) {
    var e = document.createElement(tag);
    e.className = cls;
    e.textContent = text;
    row.appendChild(e);
  }
  function saveRead() {
    var active = {},
      numbers = [];
    messages.forEach(function (m) {
      if (read[m.seq]) {
        active[m.seq] = true;
        numbers.push(m.seq);
      }
    });
    read = active;
    Bridge.settings["read"] = JSON.stringify(numbers);
  }
  function entry(row, m) {
    var v = m.msg,
      open = expanded === m.id;
    row.className = (read[m.seq] ? "" : "fresh ") + (open ? "expanded" : "");
    row.setAttribute("aria-expanded", String(open));
    child(row, "time", "", shortTime(v.at));
    child(row, "span", "source", v.app || v.package);
    if (v.title) {
      child(row, "strong", "", v.title);
    }
    if (v.body) {
      child(row, "span", "body", v.body);
    }
    if (open) {
      child(row, "span", "meta", v.package + " · " + stamp(v.at));
    }
    row.onclick = function () {
      expanded = open ? "" : m.id;
      read[m.seq] = true;
      saveRead();
      render();
    };
  }
  function render() {
    var query = el("search").value.toLowerCase(),
      list = el("items"),
      unread = 0,
      count = 0;
    list.textContent = "";
    messages.forEach(function (m) {
      var v = m.msg;
      if (!read[m.seq]) {
        unread++;
      }
      if (unreadOnly && read[m.seq] && m.id !== expanded) {
        return;
      }
      if (query && [v.app, v.package, v.title, v.body].join(" ").toLowerCase().indexOf(query) === -1) {
        return;
      }
      var row = document.createElement("button");
      row.type = "button";
      entry(row, m);
      list.appendChild(row);
      count++;
    });
    set("all", "all " + messages.length);
    set("unread", "unread " + unread);
    el("all").setAttribute("aria-pressed", String(!unreadOnly));
    el("unread").setAttribute("aria-pressed", String(unreadOnly));
    show("empty", count === 0);
    set("emptyTitle", query ? "No matches" : unreadOnly ? "All caught up" : "No notifications yet");
    set(
      "emptyText",
      query
        ? "Search by app, title or text."
        : unreadOnly
          ? "Switch to all to see your history."
          : "Use Send a sample on Android, then tap sync here."
    );
  }
  function display(state) {
    current = state;
    if (!state.pair) {
      screen("welcome");
      return;
    }
    var manual = false;
    try {
      var reg = registration();
      observe(reg);
      manual = !reg;
    } catch (ignored) {}
    var open = Feed.decryptor(Feed.parse(state.pair));
    messages = state.items.map(function (x) {
      return { id: x.id, seq: x.seq, msg: open(x) };
    });
    message(state.error);
    set(
      "stamp",
      (state.lastOK ? "Synced " + shortTime(state.lastOK) : "Waiting for first sync") +
        (manual ? " · manual only" : "") +
        (state.more ? " · more queued" : "") +
        (state.missing ? " · " + state.missing + " expired" : "")
    );
    render();
    if (view !== "options") {
      screen("inbox");
    } else if (el("question").className === "hide") {
      options();
    }
  }
  function local() {
    if (busy) {
      return;
    }
    Bridge.read(function (state) {
      try {
        display(state);
      } catch (e) {
        fail(e);
      }
    }, fail);
  }
  function sync() {
    if (busy) {
      return;
    }
    block(true);
    set("stamp", "Syncing…");
    Bridge.poll(false, function (e, state) {
      block(false);
      if (e) {
        set("stamp", "Sync pending");
        fail(e);
        return;
      }
      try {
        display(state);
      } catch (bad) {
        fail(bad);
      }
    });
  }
  function connect() {
    var p;
    try {
      p = Feed.parse(el("code").value);
    } catch (e) {
      fail(e);
      return;
    }
    block(true);
    Bridge.change(
      function (s, save) {
        if (s.pair) {
          throw new Error("Already paired.");
        }
        save(Feed.fresh(p.code));
      },
      function (err, s) {
        if (err) {
          fail(err);
          return;
        }
        el("code").value = "";
        el("reveal").checked = false;
        el("code").type = "password";
        display(s);
        start(function (e) {
          block(false);
          if (e) {
            message("Automatic sync unavailable. " + Bridge.reason(e));
            return;
          }
          sync();
        });
      }
    );
  }
  function options() {
    screen("options");
    show("question", false);
    var reg = null;
    try {
      reg = registration();
    } catch (e) {
      fail(e);
    }
    set("server", Feed.parse(current.pair).host + " · " + (reg ? "timer active" : "timer stopped"));
    set(
      "activity",
      "Last background attempt " +
        stamp(current.lastBackground) +
        ". Last successful sync " +
        stamp(current.lastOK) +
        ". " +
        current.missing +
        " missed due to retention."
    );
    el("toasts").checked = Bridge.settings["quiet"] !== "yes";
    el("previews").checked = Bridge.settings["countOnly"] !== "yes";
    show("previewOptions", el("toasts").checked);
    set("toggle", reg ? "stop automatic sync" : "start automatic sync");
  }
  function toggle() {
    try {
      var r = registration();
      if (r) {
        r.unregister(false);
        options();
        return;
      }
      block(true);
      start(function (err) {
        block(false);
        options();
        if (err) {
          fail(err);
        } else {
          message("");
        }
      });
    } catch (e) {
      fail(e);
    }
  }
  function ask(action) {
    pending = action;
    show("question", true);
    set(
      "ask",
      action === "clear"
        ? "Delete the messages saved on this phone?"
        : "Stop sync and delete this pairing and inbox?"
    );
    el("question").scrollIntoView(false);
  }
  function confirm() {
    block(true);
    Bridge.change(
      function (s, save) {
        if (pending === "forget") {
          var r = registration();
          if (r) {
            r.unregister(false);
          }
          save(Feed.fresh());
        } else {
          s.items = [];
          save(s);
        }
      },
      function (e, state) {
        if (e) {
          fail(e);
          return;
        }
        block(false);
        messages = [];
        read = {};
        saveRead();
        expanded = "";
        unreadOnly = false;
        el("search").value = "";
        message("");
        view = "";
        display(state);
      }
    );
  }
  function back() {
    if (view === "options") {
      screen("inbox");
      local();
    } else if (expanded) {
      expanded = "";
      render();
    } else if (el("search").value) {
      el("search").value = "";
      render();
    } else {
      return false;
    }
    return true;
  }
  document.addEventListener("DOMContentLoaded", function () {
    if (typeof Windows === "undefined" || !window.Bridge) {
      message("Open the installed WP8.1 app.");
      return;
    }
    if (RelayEndpoint.ip) {
      set("destination", RelayEndpoint.ip + ":" + RelayEndpoint.port);
    }
    B = Windows.ApplicationModel.Background;
    try {
      JSON.parse(Bridge.settings["read"] || "[]").forEach(function (seq) {
        read[seq] = true;
      });
    } catch (ignored) {}
    el("reveal").onchange = function () {
      el("code").type = this.checked ? "text" : "password";
    };
    el("pair").onclick = connect;
    el("sync").onclick = sync;
    el("all").onclick = function () {
      unreadOnly = false;
      expanded = "";
      render();
    };
    el("unread").onclick = function () {
      unreadOnly = true;
      expanded = "";
      render();
    };
    el("settings").onclick = options;
    el("back").onclick = back;
    el("toggle").onclick = toggle;
    el("readAll").onclick = function () {
      messages.forEach(function (m) {
        read[m.seq] = true;
      });
      expanded = "";
      saveRead();
      render();
    };
    el("search").oninput = render;
    el("toasts").onchange = function () {
      Bridge.settings["quiet"] = this.checked ? "no" : "yes";
      show("previewOptions", this.checked);
    };
    el("previews").onchange = function () {
      Bridge.settings["countOnly"] = this.checked ? "no" : "yes";
    };
    el("clear").onclick = function () {
      ask("clear");
    };
    el("forget").onclick = function () {
      ask("forget");
    };
    el("yes").onclick = confirm;
    el("no").onclick = function () {
      show("question", false);
    };
    document.addEventListener("visibilitychange", function () {
      if (!document.hidden) {
        local();
      }
    });
    try {
      Windows.UI.WebUI.WebUIApplication.addEventListener("resuming", local);
      Windows.Phone.UI.Input.HardwareButtons.addEventListener("backpressed", function (event) {
        if (back()) {
          event.handled = true;
        }
      });
    } catch (unsupported) {}
    local();
  });
})();
