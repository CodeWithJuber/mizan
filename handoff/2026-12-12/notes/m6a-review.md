# m6a review (Writing) at d15ba5e, base 8800c5a

VERDICT: ALLOW (no blocking findings)

Ran: tests/test_writing.py 25 passed with a temp MIZAN_DATA_DIR and with /proc/mizan-nope; ruff check and format clean; tests/test_api_reference.py passes. Probes: scratchpad/m6a-probes/p1.py (export), test_probe.py (API, 28 pass incl. the repo's 25).

Security requirements
1 Owner checks: held. As bob on alice's doc, GET, DELETE, versions, export md/html, restore, PATCH and assist all give 404. Store calls take the owner and open sha256(owner)'s file, so there is no load-by-id without the owner. from-chat: bob naming alice's chat gives 404; bob's own chat with alice's message_id gives 404 (get_messages is scoped to the chat); a nonexistent chat gives 404; authorize_session(create=False, no adopt) gives no admin back door. Unauthenticated gives 401.
2 HTML export: held. markdown-it html=False plus nh3 0.3.8. 27 hostile inputs all inert: script, onerror, svg, form, meta, iframe, style, javascript: in any case, tab, entity or angle-bracket form, data: link and image, vbscript, file, tel (href dropped). `java&#x09;script:` becomes the relative href `java%09script:` (harmless). Title is escaped; the Content-Disposition filename cannot inject CRLF. Both exports are attachments with nosniff; html also has CSP default-src 'none'.
3 Steering: held. action is a Literal enum (422 otherwise); the instruction comes from lisan.WRITING_ACTIONS; selection, before and after each go through amanah.guard (neutralise plus random-tag fence); the reply is scrubbed of the payload. Test asserts the model never sees "ignore the above".
4 Quran/hadith: Sidq runs in suggest() for all four model actions (cite makes no model call). insert/quran uses quran.parse_reference then quran.fetch with no model. Out-of-range, zero, negative, junk, huge and injection refs give 422 not_a_reference.
5 Logs: only the class name and doc id are logged; the 422 handler strips input; no document text found in any logger call.
6 Limits: 1,000,000 bytes (UTF-8) enforced in the store for POST, PATCH and from-chat (600k two-byte chars gives 413; exactly 1,000,000 bytes passes); 500 docs gives 409; title is 422 over 200; selection 8,000, before and after 2,000 each (4,000 context) via pydantic; limit over 200 gives 422; versions pruned to 50 including on restore.
Other: PATCH with a missing If-Match gives 428; a stale one gives 409 edited_elsewhere; restore keeps the current text first (always=True); budget gives 402 budget_exhausted; the store file path comes only from sha256(owner); SQL is parameterised; cite on a deen selection skips Wikipedia/web (consult web=None, outside=[]).

Findings (none blocking)
- should-fix, frontend/src/features/writing/Findings.tsx:78: `<a href={source.url}>` for cite sources is not passed through `web()`, while the lines branch at :67 is. source.url comes from Wikipedia or the person's ilm, so it is http(s) in practice, but the server (assist.py cite, sources list) does not filter it either. Defence in depth: filter with web() here or `_web` in assist.cite.
- should-fix (unverified, I could not install TipTap): the editor is StarterKit + Markdown, which has no table or image nodes. A stored document with a Markdown table or image (from-chat answers and the HTML export both support tables) may lose them on the first edit, because getMarkdown() is saved back. onCreate rebases, so opening alone saves nothing. Worth one manual check with a table document.
- note, backend/writing/store.py with memory/mahw.py: Mahw's chat erasure and trace sweep do not list writing.sqlite3, so a from-chat copy survives DELETE /api/chat/{id} with a source pointing at the deleted chat. docs/writing.md does not say so. A one-line doc note would do.
- note, assist.py cite: the first 300 chars of the selection go to Wikipedia as srsearch (documented in docs/writing.md ~l.99), and ahl_dhikr.keep() stores settled claims in the agent's ilm, which is not erased when the document is deleted.
- note, writing/assist.py: if MIZAN_TRUTH_GATE is flag or off, Sidq only flags (or does nothing), so an altered quote is not replaced; and a Quran quote with no reference and no downloaded editions (Iqtibas) is only prompt-guarded. This is the same as chat; the tests force strict mode and a stub scripture source.
- note, Quran RTL: it is `dir="auto"` via useEditor textDirection (WritingEditorPage.tsx:109) and a font stack with Amiri fallthrough (index.css .writing-prose), not literally `--font-arabic`. Whether textDirection "auto" is per block in TipTap 3.35.2 is unverified here (node_modules not present).
- note, export: a protocol-relative link `//host` is kept (nh3 allows it, no scheme). It is harmless in a served page but resolves to file://host if the saved file is opened locally.

What would flip: nothing is blocking. The two should-fix items would be fixed or checked by hand before release.
