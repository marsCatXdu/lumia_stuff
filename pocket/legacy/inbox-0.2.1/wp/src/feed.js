/* ES5 only. Runs in the foreground, the background worker and the interop test. */
(function (root) {
  "use strict";
  var limit = 200;
  function check(ok, message) {
    if (!ok) {
      throw new Error(message || "Invalid relay page");
    }
  }
  function crc(text) {
    var i,
      j,
      c = -1;
    for (i = 0; i < text.length; i++) {
      c ^= text.charCodeAt(i);
      for (j = 0; j < 8; j++) {
        c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
      }
    }
    return ("00000000" + (~c >>> 0).toString(16)).slice(-8);
  }
  function parse(text) {
    var code = text.toLowerCase().replace(/\s+/g, ""),
      p = code.split("/"),
      err = "Check the full Lumia code, including the last eight digits.";
    check(
      p.length === 5 &&
        p[0] === "w" &&
        /^\d{1,3}(\.\d{1,3}){3}$/.test(p[1]) &&
        /^[0-9a-f]{32}$/.test(p[2]) &&
        /^[0-9a-f]{32}$/.test(p[3]) &&
        p[4] === crc(p.slice(0, 4).join("/")),
      err
    );
    p[1].split(".").forEach(function (s) {
      check(+s <= 255 && String(+s) === s, err);
    });
    var target = root.RelayEndpoint;
    check(target && target.port >= 1 && target.port <= 65535 && Math.floor(target.port) === target.port,
      "Invalid package configuration.");
    check(!target.ip || p[1] === target.ip, "This code is for a different IP. Check the APPX.");
    return { ip: p[1], host: p[1] + (target.port === 443 ? "" : ":" + target.port),
      token: p[2], key: p[3], code: code };
  }
  function decryptor(pair) {
    var aes = new sjcl.cipher.aes(sjcl.codec.hex.toBits(pair.key));
    return function (row) {
      var box, bits, msg;
      try {
        box = sjcl.codec.base64.toBits(row.box);
        check(box.length >= 8 && box.length <= 2048);
        bits = sjcl.mode.gcm.decrypt(
          aes,
          box.slice(3),
          box.slice(0, 3),
          sjcl.codec.utf8String.toBits(row.id),
          128
        );
        msg = JSON.parse(sjcl.codec.utf8String.fromBits(bits));
        check(
          typeof msg.title === "string" &&
            typeof msg.body === "string" &&
            typeof msg.app === "string" &&
            typeof msg.package === "string" &&
            typeof msg.at === "number" &&
            msg.at > 0 &&
            msg.at < 8640000000000000
        );
        return msg;
      } catch (e) {
        throw new Error("Message authentication failed. Check the phone codes.");
      }
    };
  }
  function fresh(code) {
    return {
      version: 1,
      pair: code || "",
      stream: "",
      cursor: 0,
      items: [],
      missing: 0,
      clipped: 0,
      lastOK: 0,
      lastAttempt: 0,
      lastBackground: 0,
      error: "",
      more: false
    };
  }
  function number(n) {
    return typeof n === "number" && n >= 0 && n < 1e15 && n === Math.floor(n);
  }
  function merge(state, page, open, onNewest) {
    check(
      page &&
        typeof page.stream === "string" &&
        /^[0-9a-f]{24}$/.test(page.stream) &&
        number(page.floor) &&
        Array.isArray(page.items) &&
        page.items.length <= 32 &&
        typeof page.more === "boolean" &&
        (!page.more || page.items.length === 32)
    );
    check(
      !state.stream || page.stream === state.stream,
      "Relay storage changed. Re-pair to reset the inbox."
    );
    var next = Math.max(state.cursor, page.floor),
      lost = next - state.cursor,
      list = state.items.slice(),
      ids = {},
      newest,
      added = 0;
    list.forEach(function (x) {
      ids[x.id] = true;
    });
    page.items.forEach(function (row) {
      check(
        row &&
          number(row.seq) &&
          row.seq === next + 1 &&
          typeof row.id === "string" &&
          /^[0-9a-f]{32}$/.test(row.id) &&
          typeof row.box === "string" &&
          row.box.length <= 10924 &&
          /^[A-Za-z0-9+/]+={0,2}$/.test(row.box)
      );
      var message = open(row); // Authenticate before consuming any sequence number.
      next = row.seq;
      if (!ids[row.id]) {
        ids[row.id] = true;
        newest = message;
        list.unshift({ seq: row.seq, id: row.id, box: row.box });
        added++;
      }
    });
    state.stream = page.stream;
    state.cursor = next;
    state.missing += lost;
    state.clipped += Math.max(0, list.length - limit);
    state.items = list.slice(0, limit);
    state.more = page.more;
    // The caller keeps this in memory only. Never add plaintext to the saved state.
    if (added && onNewest) {
      onNewest(newest);
    }
    return added;
  }
  root.Feed = { parse: parse, fresh: fresh, merge: merge, decryptor: decryptor };
})(this);
