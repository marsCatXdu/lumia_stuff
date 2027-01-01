POCKET INBOX   /   0.3.17   /   LUMIA 925

Update in place

This is a phone-only update. Keep Pocket Inbox installed, including your
existing pairing and inbox. Use the updater in this folder. The original
Pocket Bridge Setup 1.0 still includes the older 0.3.16 phone build.

1. Extract this ZIP on your PC. Run PocketInboxUpdater-1.19.exe with your
   original relay.txt beside it, or choose the file in the window.
2. Close Pocket Inbox on the Lumia. Connect it by USB, unlock it, and click
   Update phone. Leave "Open the app after updating" checked. Keep the app
   installed so Windows Phone can retain your pairing and saved inbox.
3. Let the inbox finish opening. If WP asks for background access, allow it.
   Open settings to check the timer and last background attempt.

The native ARM package is version 0.3.17.0. It can update 0.3.16.0 and the
earlier recovery build 0.3.16.1. The PC needs the same WP8.1 deployment
tool as before. Keep your Android app, VPS, port and installed certificate.
Keep your private pairing files safe. The public relay.txt cannot replace
a lost pairing code. Do not send anyone your codes.

Check notification banners

Open Pocket Inbox > settings. Turn on automatic sync and notification
banners. Tap "test banner", then return to Start. On the next background
run, the app sends a local test if there is no new message. A real new
message takes priority. The request expires after five minutes. Keep the
app closed while waiting. No new Android event or public test data is
required. The timer and Android sender are unchanged.

If nothing appears, open Pocket Inbox > settings > sync details and
look at "Banner". The time and result describe the last attempt. Empty
polls leave the last result intact. A fresh tile clock alone indicates
that a sync succeeded. Only new background messages trigger ordinary
banners. Pairing, opening and manual sync remain silent.

  Submitted to Windows    The Windows Show call succeeded. Display is
                          controlled by the OS. Check the phone's
                          Settings > notifications + actions > Pocket Inbox.
  Windows disabled...     Check the phone's notification settings.
  Test queued             The task has not consumed the request yet.
                          Check "Last background attempt" and Battery Saver.
  Read banner switch      The saved preference could not be read. Turn on
                          notification banners in the app to resave it.
  Count submitted         Windows rejected the preview and accepted the
                          count-only fallback.
  Other error             Share only the Banner line and its 0x code.
                          Keep message content and pairing codes private.

A successful call cannot prove the phone displayed a banner. Turning off
notification banners continues to mute new alerts. Turning off "show
message content" leaves only the count. The test has no private content.

Choose your tile font

Open settings and tap "tile font" below "live tile". Tap a name to select it.

  Segoe WP     Uses the phone's fonts with automatic fallback.
  Local font   Uses the same bundled Open Sans and Noto Sans CJK glyphs
               as the local renderer in 0.3.14. Some emoji and scripts
               may need replacement characters.

Changing the font redraws the tile from the saved inbox. Start may take a
moment to show it. The choice applies to all tile sizes and survives the
next background sync and app restart. It leaves the inbox font, banner
text, preview settings and timer alone. If live tile is off, your choice
takes effect when you turn it on. The simpler startup layout uses a
"use local tile font" switch. Off selects Segoe WP.

Live tile on Start

The tile follows your Windows Phone accent color. If you use a Start
background picture, it can show through the tile. The splash screen and
inbox stay black. No extra setting in Pocket Inbox is needed.

Open Pocket Inbox once after the update. If you haven't pinned it, press
and hold Pocket Inbox in the app list and choose "pin to start". On Start,
press and hold the tile and tap its resize arrow to select the size.

Wide and Medium show up to the seven most recent notifications, newest
first. Each row shows up to 20 characters of the message, or its title
when there is no body. Wide adds a sender or title column. A long line
ends in an ellipsis. The top and bottom rows reserve space on the right.

The plain number at the upper right is the total unread count. It goes
away when everything is read. The time at the lower right is the last
successful local sync. An empty successful poll advances the time and a
failed attempt leaves it in place. Small shows the envelope, count and
time. Delayed polls delay the tile.

If "show message content" is on, anyone who can see Start can read the
previews. The phone needs local image files to show the custom layout.
Two sets of preview images may be present in the app's local folder.
Turning off previews clears them and hides banner text. Turning off
"live tile" clears the tile without changing the banner preference.
Neither switch changes your saved inbox.

After a sync, open settings > sync details and find "Live tile".

  Image sent      The shell accepted the update. Start may refresh later.
  Segoe WP        The renderer requested the phone's Segoe WP font.
  Segoe UI        The renderer tried an alternate system typeface.
  + local         The app used the backup font for some fields.
  local font      The bundled font drew the tile. This is the expected
                  result when you choose Local font. If you chose Segoe WP,
                  the stage and code explain any automatic fallback.
  substitutions   Some characters needed replacements in the local font.
  paused          A previous phone font render was interrupted. Turn
                  live tile off and on to retry, or choose Local font.
  guard           The file check failed. The next word identifies the
                  operation. Keep the full line for troubleshooting.
  Text tile       The shorter text layout was used. Check the error code.
  Update failed   The previous tile may still be visible.

If the line reads "Waiting for update", tap sync once and check again.
If the tile looks wrong, the Live tile line is enough for diagnosis.
Keep your relay address, pairing data and notification text private.

The bundled fonts take about 5 MiB. They have limited coverage
for emoji and some scripts. A failure drawing one field can use the
backup for just that field. If the app closes unexpectedly during a tile
update, reopen it. The marker protects against repeated font crashes.
Leave the backup active if it looks right. The marker contains no messages.

The tile remains an image so it can align both corners independently.
The phone can substitute a typeface for a particular script or resize
the final image. Actual sharpness needs checking on the Lumia.

On the phone

The last successful sync appears at the right of POCKET INBOX on all
three tabs. It stays visible during a refresh and after a failed attempt.
The line below the list shows progress, errors and reminders. It collapses
when idle to leave more room for notifications.

If the phone cannot load the two-column title or gives it no space,
the app uses the plain POCKET INBOX title. In that case, the last sync
appears below the list when there are no other status messages.

A page opens in 300 ms and Back takes 270 ms. The turn now eases in
more gradually. Back keeps existing rows and their scroll position when
the mailbox is unchanged. The buttons move with the list. Search waits
until the turn ends to open the keyboard and fill in offscreen rows.

If Windows reports animations disabled, screens change immediately.
If the phone cannot start the turn, the app tries a simple fade. The
startup fallback layout skips animations.

Swipe between all, unread and apps. The three compact buttons at the bottom
are sync (arrows), search (magnifier) and settings (gear), from left to
right. Settings includes "mark all as read" and banner previews.

The app starts with the saved inbox. Tap sync for an immediate check.
Tile updates use the existing one-minute timer.
This update makes no registry changes.

If the app closes or shows a startup error

Open Pocket Inbox again. If the previous launch saved a checkpoint, a
system dialog shows the last step and any error code. A photo of that
report is enough. No pairing information or message text is needed.

Dismiss the report and open Pocket Inbox once more. If the report mentions
a simpler list, the next launch uses tabs, plain rows and text buttons.
This mode stays on for this version and keeps the same inbox and sync.

If the app keeps closing, run Recovery\PocketInbox-Recovery.exe on the PC
with the same relay.txt and click Update phone. This restores the 0.3.10
app as 0.3.17.1. You can do this even if the inbox will not open.
If you can open it, turning off live tile first clears the preview images.
After recovery, a newer package is needed to switch back. Recovery cannot
restore deleted data.

These unsigned development packages are for the unlocked Lumia. Tests use
ARM emulation with simulated Windows services. This build still needs
verification on the phone for banner delivery and USB deployment.
