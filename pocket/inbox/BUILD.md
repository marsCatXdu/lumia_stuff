# Pocket Inbox 0.3.17 for Windows Phone 8.1

## Build

From this source directory, use Python 3 and the pinned Zig distribution.

    python -m pip install ziglang==0.14.1
    python build.py

The build targets 32-bit Windows ARM. The app uses thumbv7-windows-msvc. The small C-linkage bridge in src/dwrite_abi.cpp uses thumbv7-windows-gnu for the MinGW Windows headers supplied by Zig. Both use the Windows ARM procedure call convention with hardware floating point. The build creates import libraries from the three definition files and links native app-container PE images with LLD. It generates a generic APPX in updater and refreshes the embedded template digest in Package.cs. Run updater\Build.cmd on Windows with .NET Framework 4.5 or newer to build the USB updater in this source directory. The desktop updater adds the public relay address and certificate from relay.txt and rebuilds the APPX block map. Use the updater for deployment. The generic template has no relay configuration.

## Phone implementation

- src/ui.cpp starts Windows.UI.Xaml.Application through the Windows Runtime ABI. The build embeds Home.xaml, Item.xaml and the fallback generated with Tabs.xaml and SafeActions.xaml as UTF-16 constants. XamlReader creates the Grid, Pivot, ListView, DataTemplate and other native controls. Notification text goes directly to TextBlock properties. No message is parsed as markup.
- src/abi.h and ids.h provide the WinRT interfaces. Calls use vtable indexes including the three IUnknown and three IInspectable entries. A delegate instead has three IUnknown entries followed by Invoke. Recheck the original interface definition in Windows metadata when changing a call. Do not append newer methods to an older interface.
- src/schedule.h registers TimeTrigger(1, false) for PocketInbox.Sync. It checks the class and new registration before removing PocketBridgeMinute. No system files or registry values are changed. The one-minute experiment uses the matched timer pair and the shorter policy. Manual sync remains available independently.
- src/worker.cpp exports the in-process activation factory. The task completes its work inside Run. src/platform.cpp supplies HTTPS, WinRT authenticated decryption, settings, file access and toast delivery. There is an 11-second timeout on the request. No credentials are embedded in the generic package.
- src/data.cpp retains mailbox-v1.json and the read settings from 0.2.1. The exclusive sync.lock serializes readers and writers. A page of up to 32 messages must authenticate before the cursor is committed. A background toast follows a successful write. Storage is limited to 200 encrypted envelopes. The pairing code in local app storage contains the decryption key, as in 0.2.1. Treat the whole data directory as sensitive. The bundled jsmn parser includes its MIT license.

## Local notifications in 0.3.17

A test with the 0.3.16 ARM binary reproduces the missing banner while the cursor advances and the tile refreshes. With the quiet key absent, a simulated successful lookup returning a null object or an injected E_POINTER stops the worker. The old switch interprets the same read failure as enabled. A different failure, a rejected ToastNotifier.Show, produces the same visible behavior because the old code discards the result. The phone's exact failure is still unknown.

Both the settings screen and task now call bannerAccess. It uses IMap.HasKey before Lookup for quiet. A confirmed missing key inherits the original enabled default. An explicitly muted or unreadable existing key stays silent. The worker checks IToastNotifier.Setting when available and records a block or HRESULT separately from mailbox status. A failed policy query still allows the regular Show call. The reported result covers synchronous submission only. A failure before submission or a rejected argument permits a single count-only attempt. Access denial, an ambiguous Show failure or a successful call never triggers a retry.

The test button schedules a single local check during the next invocation of the existing background task, even if HTTPS is unavailable. Requests expire after five minutes. The worker clears the request first and always prefers a real committed batch. Clear, unpair, disabling banners or stopping automatic sync cancels a pending test. Diagnostics use local timestamps, constant labels and HRESULTs. The banner result contains no message data. The test uses no new timer or API on the server.

Run the focused ARM tests with **python tests/arm.py fixtures.json --banner-only**. The ordinary suite includes the same tests and checks that tile, foreground and background behavior are preserved. The tests use simulated Windows notifications. Actual Action Center delivery requires physical hardware.

## Choosing the tile font in 0.3.16

The settings ComboBox in Home.xaml has two static choices, Segoe WP at index 0 and Local font at index 1. The app uses the ISelector SelectedIndex and SelectionChanged methods already used for the inbox lists. The recovery layout uses a ToggleSwitch so it can still load if the picker causes a XAML error. The event handler ignores selection loss, duplicate events and events while restoring settings. A rejected write restores the saved selection and displays the operation error.

The local setting tileLocalFont stores yes for the bundled renderer and no for the phone renderer. An absent key selects Segoe WP. This unversioned preference is independent of the last result in tileResult.0316. An automatic fallback never writes the preference. Choosing Local font skips component activation and leaves the interruption marker alone. Explicitly selecting Segoe WP retries the phone renderer when the tile is enabled. The live tile switch retains the previous retry behavior for the phone font.

Both hosts read the choice under tile.lock before drawing all sizes. A change with live tile enabled schedules an offline repaint with the current mailbox snapshot. A busy worker can finish before a pending repaint. The normal dispatcher retry handles the latest choice. No immediate network request, read-state change or timer registration is needed. When the tile is off the preference is saved without painting.

ARM tests cover the normal picker, the simpler settings switch, reopening the app, switching during a queued repaint, a rejected write, disabled tiles, hidden previews, automatic fallback and background updates with both choices. Local mode is checked against the same three example PNG hashes used for 0.3.14. Tests simulate XAML and DirectWrite, so the actual picker and shell refresh need a device check.

## Protecting system font rendering in 0.3.15

An accepted image followed by “local font · guard 0x80004003” in 0.3.14 means beginSystemRender returned before the activation call. The same result was reproduced under ARM emulation with a null returned from Lookup, a failed read and a failed write of the guard setting. The old code combined these paths in one diagnostic. The phone's specific failing call remains unknown.

Both PocketInbox.exe and Sync.dll hold tile.lock during publication. The renderer now opens tile-ink-v1.guard in the local app folder with exclusive access and OPEN_ALWAYS. Only an empty marker can be armed. The worker writes a single byte and checks the length before calling the font component. It retains the handle until all DirectWrite and renderer references have been released. A normal return closes and truncates the marker while the outer lock is still held. This includes ordinary rendering errors that return to the caller.

If the host terminates inside the renderer, a nonempty marker tells the next host to use the packaged fonts without another activation. Turning the live tile off and on requests a retry. Its exclusive truncate cannot clear a marker while a worker holds it. A failed check uses the packaged renderer and records the failing operation. Failure to clear the marker is also reported. The check protects against repeated process interruptions. Persistence across abrupt power failure is not guaranteed.

The app still uses local settings for preferences and tileResult.0315 for the last publication status. The marker contains no text or profile data. No registry, timer, relay, display size or typeface changes were made in this version. The 0.3.14 notes below describe the same rendering and fallback behavior, with the old guard superseded by this section.

The ARM harness simulates exclusive file access, interruption in either host, failed opens, file-size checks, short and failed writes, failed cleanup, overlapping manual retries and a rejected legacy setting. It verifies that the marker is present before activation, that an interrupted draw falls back to seven rows, and that the packaged PNGs still match the 0.3.14 checksums. DirectWrite itself is simulated. The physical phone must confirm the typeface and the behavior of its filesystem.

## Tile text and clock in 0.3.14

The foreground and background hosts share the same renderer. For two medium tiles across a Lumia 925, ink.h targets 691 x 336 pixels for Wide, 336 x 336 for Medium and 159 x 159 for Small. These are design targets. Actual shell scaling and display sharpness require a device check. tilelayout.h places the seven baselines at integer positions in the output bitmap. tilepng.h encodes white on transparent pixels at that resolution. Both corners use full opacity. The original body, sender, unread and sync positions are preserved proportionally.

tile.cpp activates TileInk.dll under tile.lock with the tileInk.0314 interruption marker. The private interface in ink.h has a new IID because it now paints one field per call. A publication holds one DirectWrite factory and shares text formats across all sizes. ink.cpp first requests Segoe WP and tries Segoe UI if format creation fails. The reported family indicates the format request. Windows can still use another typeface for individual glyphs. No Microsoft font data ships in this package.

The renderer tries natural and then symmetric antialiasing and supports both three-channel and single-channel glyph masks. On a failed field, tilefont.cpp clears that field, loads the local font pages on demand and paints only that field with the packaged font. If the component cannot activate or the previous draw was interrupted, the entire tile can use the local path. The tileResult.0314 diagnostic includes the first system failure stage and HRESULT even after a successful image submission. The system path can be retried by turning the live tile off and on after a pause.

The sync clock uses the local time of the last successful poll. clockLabel removes bidi and zero-width controls, normalizes spaces, digits and common colon variants and preserves the local AM or PM marker. The local renderer skips missing clock glyphs so a missing marker cannot produce a square. This cleaning applies only to the clock on the tile.

tests/ink_test.py checks that clean and marked 12-hour and 24-hour inputs produce byte-identical PNGs at all three sizes, both with the packaged fonts and with simulated DirectWrite. It forces a single sender to fail and compares pixels outside that field. It also verifies interface version checks, reuse of the factory and that the system path reads no local font pages. These ARM tests use host fonts for the DirectWrite simulation. They cannot confirm on-device typeface selection or sharpness.

The older tile notes below describe the implementation in each named version. The dimensions and selection order above remain current. See the 0.3.15 section for the current guard and diagnostics.

## Packaged tile fonts in 0.3.13

The four preview lines followed by the unread and sync footer identify the reduced text binding. The old build could select it without recording why. It could also reject a whole image because a single field contained only invisible characters. There is no per-device error trace to isolate what happened on the Lumia.

The app and Sync.dll now link tilefont.cpp directly. tilelayout.h defines one geometry shared by this path and the optional system shaper. The common path does not call DirectWrite or RoActivateInstance for PocketInbox.TileInk. The timer task reads font pages from the installed package and writes preview images only to local app storage. It uses the path established while opening the inbox, retries temporary sharing violations twice on the worker and reports the outcome under sync details. An accepted image submission cannot confirm what the shell actually displays.

The packaged font contains Latin, Greek, Cyrillic, common punctuation, kana, and basic unified CJK ideographs. Its bitmap records hold the advance in 1/64 pixels, signed bearings, dimensions and 2- or 4-bit coverage. The runtime selects glyphs for all three sizes before drawing. It reads the required 128-codepoint pages and keeps a bounded 160 KiB glyph buffer plus one 40,001-byte input buffer. Ordinary builds use src/TileFont.dat. To regenerate that pack on Linux, use src/make_font.py with Pillow with RAQM, NumPy, fontTools, Open Sans 1.10 and Noto Sans CJK SC 2.004 from the indicated system paths. The license notices ship in the source and the installed package.

When characters need shaping or lack a packaged glyph, the app first attempts the system renderer. If it is unavailable, the local engine can use a base character or a square for missing characters. The system draw guard is tileInk.0313. Interrupted system rendering does not disable the local path. tileResult.0313 stores the most recent submission type, count or error stage without message content. The text template remains the last resort for storage or shell errors. Turning previews off or clearing the inbox removes the previous local previews.

The first cases in tests/ink_test.py exercise the actual linked ARM renderer and read real font bytes from the APPX with no simulated typography. They verify all three output PNG digests for fixed bilingual messages, pixel positions, line spacing, clock progression, activation failures, missing glyphs, settings, file sharing, privacy and fallback recovery.

## Tile crash fix in 0.3.12

After the list becomes visible, a thread-pool callback draws the Start tile. Sync.dll also draws the tile after the mailbox commit and toast. In 0.3.11 the renderer dispatched GetMetrics to slot 51 (GetUnderline) and Draw to slot 49 (GetFontStretch). Those methods take different arguments, including output pointers the caller never supplied. The test double used the same erroneous indices and missed this failure.

The new bridge calls IDWriteTextLayout::GetMetrics and Draw by name through the C interface in dwrite.h. Compile-time checks verify the offsets used by the emulator (60 and 58 respectively), including all inherited IDWriteTextFormat entries. The remaining DirectWrite calls use named indices checked against the same header. The regression test rejects either of the old calls.

In 0.3.12, under tile.lock, both hosts set tileInk.0312 to busy before loading the renderer. A normal return clears the marker, allowing a retry on ordinary errors. If the next lock holder sees an unfinished draw, it records paused and sends the reduced text template. An explicit live tile re-enable resets a pause. The marker contains no personal data. This safeguard depends on persistence of the local setting across termination. The tests interrupt GetMetrics after a foreground launch and a background commit, then verify text fallback, continued polling and manual recovery in fresh hosts.

## Start tile in 0.3.11

The foreground app and Sync.dll share src/tile.cpp. A successful poll publishes the local time from lastOK, even on an empty page. A changed page must commit before publication. Automatic sync authenticates at most seven additional saved envelopes for previews. No new network request or timer is needed. Turning off banners leaves the tile active. The preview preference covers both.

The primary tile uses WP 8.1 image bindings for Small, Medium and Wide. The shell supplies its accent or background picture behind the transparent pixels. The worker clears any system badge from an older install. The number in the upper right is drawn as white text and disappears at zero. The lower right uses the same local clock format as the inbox title. The first and last row widths shrink to fit their remaining space. Wide gives the sender or title a separate column. The body is limited to 20 visible characters before pixel fitting. The truncation helper groups UTF-16 pairs and common combining marks, modifiers and joined emoji. It is not a complete Unicode segmentation implementation.

The separately activated native component PocketInbox.TileInk in TileInk.dll imports DirectWrite. Its in-process interface is in src/ink.h. The other binaries do not load DirectWrite at startup. An IDWriteTextLayout measures each line with the phone's fonts. The renderer in src/ink.cpp uses IDWriteGlyphRunAnalysis to turn shaped runs into white alpha masks without a foreground window. src/tilepng.h encodes the masks into indexed PNG with a transparency table. The maximum encoded size per image is 190 KiB. The 744 by 360, 360 by 360 and 170 by 170 outputs are transparent over the shell background.

The worker writes one set of PNGs before submitting their ms-appdata:///local/ URIs and alternates between two sets. The files pocket-[smw][01].png may contain readable notification text. The app truncates preview files when the user disables previews or the tile, clears data or unpairs. Treat the local folder and any backups as sensitive. The shell may keep copies outside the app's control. Before installing a recovery build, turn off the tile if possible.

Read, settings and startup repaints run on the thread pool after the app captures short snippets. They do not take the mailbox lock. A separate tile.lock serializes writers. A saved status and generation guard against stale foreground snapshots. If the shell rejects the three-size notification the app tries two image bindings. On rendering or submission errors the app tries a smaller text layout and records a diagnostic code in settings. That fallback cannot independently align both corners. A silent shell failure cannot be detected by the app.

## Tile tests

The tests load the actual ARM renderer alongside PocketInbox.exe or Sync.dll. tests/ink_test.py emulates the DirectWrite API using host font metrics and glyph masks. The ARM component runs its own text fitting, glyph callbacks, clipping and PNG encoder. Tests decode the results, check all PNG CRCs, transparency, row positions, clock and count separation, empty and failed polls, stale repaints, hidden content and recovery from failures. Use Open Sans and Noto Sans CJK on Linux for comparable sample metrics. On the Lumia, check the exact font, tile scaling, transparent background, image refresh timing, background resource use and pinning. The emulator cannot confirm those.

## Inbox title in 0.3.7

Home.xaml restores the native Pivot and its plain POCKET INBOX title from 0.3.5. The Pivot handles placement above the tabs. The app loads InboxTitle.xaml separately and sets IPivot.Title to the two-column Grid. The title and LastSync text have explicit foreground colors. The left column fits the label and the right column aligns the last successful sync to the right. The alternative layout in Tabs.xaml has its own header and works without a Pivot.

The heading code in src/ui.cpp retains the original title. After layout it measures the content width, allowing 19 logical pixels on each side. While the inbox is visible, it checks the arranged width and height on later dispatcher ticks. A missing or rejected header leaves the original title in place. If the custom title still has zero width or height after layout, the app restores the original and shows the timestamp in the idle status line. Resizing and returning to the inbox trigger another measurement when the custom header is active.

updateStatus formats shown.lastOK using the local clock. A successful poll updates the time even when it adds no messages. Pending and failed attempts leave the previous successful time in the header. The status line below the list shows progress, errors and reminders.

## Page transitions in 0.3.8

The Windows Phone [MSDN Magazine navigation guidance](https://learn.microsoft.com/en-us/archive/msdn-magazine/2011/april/msdn-magazine-mobile-matters-windows-phone-navigation-part-2-advanced-recipes) suggests a 300 ms upper limit for the full transition. This is historical design guidance. The following durations are choices for Pocket Inbox. No measurements of the Lumia shell are implied.

Windows.UI.Xaml.Media.Animation.Storyboard drives opacity and PlaneProjection.RotationY. The pivot is near the left edge. The incoming page uses quadratic ease-out. The outgoing page accelerates as it fades out. The incoming opacity rises faster through the middle of the turn to avoid a pronounced dip. The rotation of the outgoing page ends after that page becomes transparent, which limits its angular velocity while visible.

| Direction | Outgoing rotation | Fully faded out | Incoming rotation | Incoming delay | Total |
| --- | --- | --- | --- | --- | --- |
| Forward | 0 to +58° over 170 ms | 130 ms | −64° to 0 over 225 ms | 75 ms | 300 ms |
| Back | 0 to −54° over 155 ms | 115 ms | +58° to 0 over 205 ms | 65 ms | 270 ms |

The inbox Pivot, status line and toolbar share one visual container. Its height stays fixed while turning away. Search defers focus until completion so a keyboard resize cannot interrupt its entrance. A waiting local sync result is applied after the turn. The network request and the one-minute worker keep running independently.

The foreground app keeps one unused storyboard per direction. An idle dispatcher tick parses at most one. A tap can load one on demand if the app has just opened or navigation is rapid. Every storyboard is used once to keep completion callbacks distinct.

The foreground app changes the logical destination immediately. The outgoing screen cannot receive taps. Completion collapses it, releases both projections and restores hit testing. A second navigation finishes the previous transition first. Completion handlers check the storyboard identity, so callbacks from a canceled animation cannot affect a new one. The existing dispatcher also checks for a missed completion after 900 ms. It never drives the animation frames.

A system request to disable animations, initial display, the basic fallback layout, Pivot swipes and in-place updates skip the effect. If an on-demand turn fails, the app uses the 200 ms Fade.xaml transition for the session. If that also fails, subsequent navigation is immediate.

## List performance

The list cache is local to the active mailbox snapshot. All and search update the title brush of a changed message in place. Unread removes the read row and fills a vacancy if more messages are available. Changes to the mailbox invalidate the lists. Filters, app selection and read counts invalidate the affected views. A failed incremental update falls back to repopulating that list. The alternative startup layout uses plain rows and skips reuse.

An animated entrance into a new list starts with up to 12 rows. Each subsequent dispatcher tick can add up to ten rows until the current page is complete. Existing populated lists keep their rows on return. The normal page size remains 32 plus a link for more when needed.

The ARM tests count actual template loads and collection changes against simulated Windows services. With 32 saved items, Back from a message, Settings or a search result previously constructed 32 row templates on each return. Repeating these paths with unchanged data in this version constructs zero. A first search prepares 12 rows before the turn and fills the other 20 afterward. These counts do not measure GPU load, frame rate, input latency or real device rendering.

## Native layout

The 0.3.2 build opened successfully on the Lumia 925. This version keeps its single Border attached to Window.Content and replaces only the child when the inbox is ready.

- The root Border receives absolute padding from StatusBar.GetForCurrentView().OccludedRect after window activation, on resize and when the app comes back into view. It uses logical pixels and reserves 24 at the top if Windows cannot report a usable rectangle. The inset applies to the Pivot, search, settings, pairing and reading screens.
- Home.xaml defines a shared ListViewItem style for all, unread, apps and search results. HorizontalAlignment and HorizontalContentAlignment both stretch. Item.xaml uses the remaining width for the app name and a right-aligned automatic column for the time. Long text is trimmed in the list. Open a message to read its body.
- Three compact AppBarButton controls use the phone's Sync, Find and Setting icons. They sit in a centered horizontal panel with a minimum target height of 48. The app keeps the existing IButtonBase.Click handlers. No Page, Frame or BottomAppBar is required.
- The basic layout omits the AppBarButtons and shared style so a failure in either can still be diagnosed and bypassed. SafeActions.xaml keeps the previous text buttons available in that mode.

## Startup and recovery

- The first dispatcher turn reads a local snapshot synchronously. This keeps the worker and first layout separate. The snapshot is limited to 200 entries and 2,270,000 file bytes. Decryption can delay opening. A busy lock retries on later ticks for about 15 seconds. Startup never calls the network or commits a mailbox. Later reads and manual sync still use the system thread pool.
- After building the grid, the app waits for Loaded and another dispatcher turn before adding list rows. The first timer request follows initial rendering. A previously disabled automatic sync stays disabled.
- The local setting PocketInbox.0316.Launch records a fixed operation name, an optional XAML exception label and an optional HRESULT. No notification text or credentials are recorded. Stages 40 through 48 cover local data. Stages 20 through 29 and 100 through 129 cover XAML creation and control binding. Stages 50 through 55 cover layout and rows. Stages 34 through 36 cover background access and the final dispatcher turn.
- After interruption, the next launch consumes the marker and shows a CoreApplication system dialog independent of XAML. For an interruption in the visual stages, PocketInbox.0316.Basic selects a layout without Pivot or DataTemplate on subsequent launches of this build. This uses the same mailbox and background task. A premature close may also leave a marker. Failures before the marker can be written cannot be diagnosed this way.

## Checks

Run these commands from this directory. The fixture generator needs the prior Pocket Inbox 0.2.1 source tree with its Android sender, tests, pair.py and server, and a JDK. All network requests in the fixture generator go to a temporary loopback relay. Use disposable test data only.

    python -m pip install pefile==2024.8.26 unicorn==2.1.4 cryptography "Pillow>=10.1"
    python tests/package.py
    python tests/fixtures.py PATH_TO_0.2.1_SOURCE > fixtures.json
    python tests/arm.py fixtures.json

The title tests cover delayed layout, rotation, a hidden Pivot, failed title creation, zero-sized headers and timestamp updates after background and manual sync. The navigation tests exercise nested results, forward and reverse targets, interrupted transitions, stale callbacks, disabled animations and simulated failure paths. The ARM tests check the XAML passed to the runtime, the three action handlers and the padding submitted for different status bar rectangles, including a missing reading and repeated resize or visibility events. The two fixture commands assume a UTF-8 shell. The emulator runs the three ARM images. It supplies test doubles for Windows, including XAML controls, HTTP, crypto and storage. It checks mailbox migration, Android-authenticated payloads, duplicates, corrupt data, commit failures, banner preferences, pairing, read state, search, pivots, clear and unpair, and timer handoff including a failed registration. Tests also cover an injected 0x80004003 during delayed layout, the system report and fallback tabs, an invalid mailbox, a busy lock and paging with a full inbox. It cannot verify the phone's XAML layout or parser, availability of APIs, actual TLS trust, background activation or timing.

The desktop smoke test compiles tests/PackageSmoke.cs and updater/Package.cs together as a console EXE using the same embedded APPX and framework references as updater/Build.cmd. Pass a disposable public relay.txt and a destination APPX. Run tests/package.py with that APPX as an extra argument. The recovery APPX preserves the 0.3.10 native executable and background DLL. Only the manifest version and block map change so the updater can install it as 0.3.17.1.
