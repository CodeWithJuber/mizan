# PR M (MIZAN in your own browser): questions only live docs or a real browser answer

Each is written so a person with the docs or the browser can answer it in one look.
What the extension does today without the answer is given after each.

## Safari (macOS and iOS, through `xcrun safari-web-extension-converter`)

1. Does Safari 17/18 support `declarativeNetRequest.updateSessionRules` with a rule whose
   `condition` has both `tabIds` and `requestMethods` (`post`, `put`, `patch`, `delete`,
   `connect`, `other`)? Today: the extension calls it before every action the person was
   not asked about; if Safari rejects the rule, that action is refused (`failed`) rather
   than done unheld, so in Safari MIZAN could then only read and do the actions the
   person allowed (`send`).
2. Does Safari honour `optional_host_permissions` with `permissions.request()` from an
   extension page per site, or does it grant per site only through its own Settings UI?
   Today: the popup asks with `permissions.request`; Safari may show its own prompt.
3. Does Safari's MV3 `background.service_worker` stay alive while a WebSocket receives a
   message every 20 s (Chrome 116+ does)? Today: a 30 s alarm reconnects if it was stopped.
4. Does `webRequest.onBeforeRequest`/`onErrorOccurred` (non-blocking) fire for requests
   from a tab in Safari, and with what `method` casing? Today: read upper-cased; if it
   never fires, a held request is reported only when the page-level hold saw it.
5. Is `chrome.storage.session` available in Safari's MV3 (used to remember MIZAN's tab
   id across a restarted worker)? Today: the call is wrapped; without it the tab id is
   kept in memory only and a restarted worker opens a new tab.

## Firefox (desktop and Android)

6. Does a Firefox MV3 event page (`background.scripts`) stay alive while its WebSocket
   receives a message every 20 s, or is it suspended after 30 s idle regardless? Today:
   the 30 s alarm reconnects; a step sent while it is suspended waits for that.
7. Are `data_collection_permissions.required: ["websiteContent", "browsingActivity"]`
   the right categories for an extension that reads pages the person allowed and sends
   their text to the person's own server (not to the developer)? AMO review decides;
   `web-ext lint` 10.9.0 passes them with no warning at strict_min_version 140/142.
8. Does Firefox for Android allow `tabs.create`/`tabs.update` of a tab the extension then
   drives, and `scripting.executeScript` into it? Not tested (no Firefox binary here).

## Every browser

9. `tabs.captureVisibleTab`: Chromium 1243 (measured in the e2e) refuses with "Either the
   '<all_urls>' or 'activeTab' permission is required" when the extension holds only the
   site's host permission. Does Firefox 140 accept a host permission for the page (MDN
   has said `<all_urls>` or `activeTab`)? And does pressing the toolbar button on MIZAN's
   tab (granting `activeTab`) let a later automated step capture it until the tab
   navigates? Today: the step is refused with `no_picture` and words that say so.
10. Is the message text "Could not establish connection. Receiving end does not exist."
    the same in Safari when no page script listens? The extension re-injects its page
    script only on that text, so an action whose page navigated is never sent twice; on
    any other text it counts the action as done. If Safari words it differently, a read
    on a fresh page answers `changed` (read again) instead of being retried once.
