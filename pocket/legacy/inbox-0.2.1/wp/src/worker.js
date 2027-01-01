/* No HTML, network URLs or scripts are loaded from the relay. */
(function () {
  "use strict";
  var task = Windows.UI.WebUI.WebUIBackgroundTaskInstance.current;
  function finish(ok) {
    try {
      task.succeeded = ok;
    } finally {
      close();
    }
  }
  try {
    importScripts("sjcl.js", "endpoint.js", "feed.js", "bridge.js");
    Bridge.poll(true, function (error, state, added, newest) {
      if (!error && state && !state.error && added) {
        try {
          Bridge.notice(added, newest);
        } catch (toastError) {
          /* A toast is optional after the durable write. */
        }
      }
      // Offline attempts recorded in the mailbox are completed work.
      finish(!error);
    });
  } catch (e) {
    finish(false);
  }
})();
