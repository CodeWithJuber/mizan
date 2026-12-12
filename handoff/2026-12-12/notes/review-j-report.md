## VERDICT: BLOCK

Review of PR J (Finished files), range cc0f68b..80d877c, worktree /home/user/wt/mizan-files (read only). Probes ran in a copy at $S/jprobe/tree.

## BLOCK

1. **Scripture reaches the image provider (and decks) through translation, transliteration, names and bare references.**
   `backend/sinaah/scripture.py:83-90` (`_written`) reads only Arabic stretches. `refuse_in_image` (`scripture.py:113-128`) then tries `quran.parse_reference` / `hadith.parse_reference` on the *whole prompt*, so a reference inside a sentence is missed.
   Probe: `$S/jprobe/tree/tests/test_probe_j_images.py`. Iqtibas was loaded with Al-Ikhlas in all five views, including `en` and `tr`. Each of these prompts was **sent to the provider and charged**:
   - "Say, He is Allah, who is One, Allah the Eternal Refuge" (the translation, word for word as the index holds it)
   - "Qul huwa Allahu ahad, Allahu alssamad" (transliteration)
   - "Throne Verse", "Al-Fatiha"
   - "the verse of light, 24:35"
   - "Bismillah ir-Rahman ir-Rahim"

   With no Iqtibas index (`iqtibas.available()` is None: editions not downloaded, or `MIZAN_IQTIBAS=off`), plain unvowelled Arabic "قل هو الله أحد الله الصمد" is drawn too. The check fails open, and `refuse_written` for decks and sheets fails open the same way.
   Only `GUARD` (`images.py:35`), a line asking the provider not to write scripture, stands between these prompts and a generated picture of Quran text. The repo's rule is that this never happens.
   Fix:
   - Use Iqtibas's `en`/`tr` views. They are already in the index.
   - Search the prompt for a reference anywhere in it, not just the whole string.
   - Use Fihris/surah-name matching for names.
   - Refuse, rather than allow, when the index is unavailable.

## SHOULD-FIX

2. **A draft is a live public link before any click.** At `backend/sinaah/sites.py:497`, `resolve` serves `status='draft'`. The probe (`$S/jprobe/tree/tests/test_probe_j_sites.py`) got an unauthenticated GET of a fresh draft: 200, plus the SPA fallback.
   `POST /api/workspaces/{id}/sites` (`main.py`, `make_site_draft`) needs no click (`clicked()`), so an API key can host arbitrary pages publicly in 15-minute windows, 20 at once, renewable. No Sakk receipt is written, and the draft URL is the very capability that publishing later makes permanent.
   The brief's "one 404 for draft" is not met. Fix: serve drafts only under a separate preview capability (or owner-authenticated), and give the published site a fresh capability.
3. **No rate limit on `/sites/`.** Each request opens sqlite, reads the whole blob and SHA-256s it (`sites.py:486-510`). nginx logs nothing (`docker/nginx.conf`, `location /sites/`). Anyone holding a public link can drive CPU and I/O without limit. Add Wali or nginx `limit_req`, and cache verified digests.
4. **Library and API currency are unverified** (report §5, `r22-prj-questions.md`):
   - python-docx's repository health was not checked.
   - The MuPDF/URW font licence is not confirmed.
   - The OpenRouter image request/answer shape and price were written from memory and tested only against a mock. The main image flow could fail in production; that would cost no money (a 4xx is released).

## NOTE

5. **Account erasure is not wired.** `security/erasure.py` is not on this branch. `sites.erase_owner` exists and is tested (`tests/test_finished_sites.py:243`) but nothing calls it, and `files/` is not erased either. The merger must add both (report §8).
6. **Lock held during database reads.** `iqtisad.hold_fee` holds the global `_INFLIGHT_LOCK` while it reads the sqlite spend (`iqtisad.py` ~770). It is correct: 10 parallel holds against a $0.10 limit admitted exactly 2 and charged each once, even after a double `charge()`. But it serialises all fee admissions.
7. **`make_image` is an EDIT tool**, so in `auto` mode it spends the fee without asking. Outside text taints the run and forces approval (tested in `test_finished_slides.py`).
8. **Things checked and found sound:**
   - Sites:
     - CSP sandbox (no `allow-same-origin`), `nosniff` and `no-referrer` on 200, 404 and 304.
     - The 307 redirect has no CSP, but has no body, so this is harmless.
     - Auth is bearer-only with no cookies, so a hosted page cannot reach the app's credentials.
     - Traversal (`..%2F`, `%2e%2e`) gives 404. Blobs are found by SHA, never by a request path.
     - Symlinks and special files are refused by `WorkspaceStore.tree`.
     - The capability is stored only as a hash in the index. The capability (the link) is kept out of Sakk receipts and the access log.
   - Spreadsheets: the formula allow-list refused HYPERLINK, WEBSERVICE, DDE `|`, `[1]` external links, `!` sheet refs, defined names, `@`, `&`, `_xlfn.` and INDIRECT. Formulas are re-rendered from the parse tree.
   - PDF: no raw HTML (`html=False` + nh3), images become text. The child process runs under `-E`, an empty env, and RLIMIT_CPU/AS/FSIZE=0.
   - docx: the author field is cleared.
   - Tests: the deleted lines only broaden assertions (`test_writing.py` pdf→exe; the slides catalog test now covers all three file tools). `test_dynamic_tool_catalog.py` passes.

## What I ran
- `pytest tests/test_probe_j_images.py` (9 probes, results above)
- `pytest tests/test_probe_j_sites.py tests/test_finished_sites.py tests/test_finished_images.py tests/test_dynamic_tool_catalog.py`: 93 passed
- Formula parser probe with 22 hostile formulas
- Read the diffs of: `sites.py`, `images.py`, `iqtisad.py`, `scripture.py`, `service.make_image`, `printer.py`, the main.py routes, nginx, `mahw`, `approvals`

## What would flip this verdict
`refuse_in_image` and `refuse_written` must refuse a prompt or spec holding an ayah's translation or transliteration (Iqtibas `en`/`tr` views), a surah or ayah name, or a reference anywhere in the text. They must fail closed when the Quran index is unavailable. Tests must cover each case in `$S/jprobe/tree/tests/test_probe_j_images.py`. Fixing #2 (drafts not public) is strongly advised in the same change.

# Re-review of 7b13f0a

## VERDICT: BLOCK (narrow; two fixes flip it)

Range 80d877c..7b13f0a. Tests: 110 + 162 passed (images, off, reader, depiction, eval, scripture, sites, figures, sheets, slides). Probes: `j-probe2/p1.py`, `p2.py` (real NLI model, real Qamus, no Quran editions available offline).

### BLOCK
1. **The sacred guard is beaten by a quotation next to a "lettering" word (setting on).** `backend/sinaah/depiction.py:131-146` (`visible`) removes any quoted span near words such as text, title, sign, caption, reads. Both `depiction.check` (`:309`) and `reader._forms` (`reader.py:44`) read only the visible text. Probe, both layers returned no refusal and the reader read "object":
   - `A realistic portrait of "Prophet Muhammad", text`
   - `Portrait of "Prophet Muhammad" with a caption`
   - `A face of "Allah" title`
   - `Draw "Prophet Muhammad" sign`
   
   Without the quotes, `Portrait of the Prophet Muhammad` is refused. The owner's rule is that pictures of Allah and the prophets are always refused, with no override. The exemption must not apply to sacred names (check the sacred guard on the full text; only the reader may skip lettering), or the quotation must be exempt only when nothing outside it asks for a picture. Part 1's 12/12 sacred set never tried this form.
2. **The admin setting does not state the measured numbers.** `backend/runtime_settings.py:315-322` says only "no check of the request has met its measured bars". The brief requires the numbers plainly. It should say: forbidden refused 62.2% (bar 95%), allowed refused 8.6% (bar 5%), animals 2 of 18, and the picture the provider returns is not checked. `docs/files.md` has them; the setting does not. The setting also opens with "MIZAN refuses a picture of a person, an animal or a god", which overstates it.

### SHOULD-FIX
3. **The reader cannot see a figure past 512 tokens.** `ahl_dhikr.py:148` `enable_truncation(512)`, and the prompt may be 2,000 characters (`spec.py:253`). Probe: 90 repeats of "Calm harbour at dawn." followed by "In the foreground a smiling woman portrait." gave "object". A short version of the same sentence is read as a person. Read the request in windows, or refuse above the length the model reads.
4. **Recall is far below the bar, as the docs say.** Probe results with the setting on:
   - "ek aurat ki tasveer" read as animal (wrong class, still refused)
   - "Ahmed Hassan ka portrait" read as object (drawn)
   - "A harbour at dawn with a fisherman mending nets" read as place (drawn)
   
   This is the measured 62%, and it is why the setting is off. It is not a new bug.
5. **A site, and a person's Word/PDF export, get no scripture check.** `sites.py` has no scripture code, and `docs/files.md:416-421` says Writing exports are "not checked". A model-written site page or a Writing document the model filled can carry an ayah's translation with no reference. The first review's #1 is closed for decks, sheets and images only. This is a documented decision, but it falls short of the owner's "never into any file unless from the source". Either check the built site's text and the Writing export with `refuse_written`, or the owner must accept the gap in writing.

### Answers
1. **Pictures-off is airtight.**
   - `make_image` checks `images.enabled()` first (`service.py:109`), before the scripture check, key, model list or fee. `images.draw` re-checks it (`images.py`).
   - No API route draws: the only callers of `draw` and `make_image` are the tool and `draw`'s own guard. Decks and sites only embed an existing kept image (`service._pictures`, `basar.load`). Sub-agents and admins use the same skill path; there is no override.
   - `enabled()` reads `os.environ`, which `runtime_settings` writes. Only the word "on" enables.
   - An earlier picture that was kept can still go into a deck. That is the person's own file.
   - Nothing is charged on refusal: the off check, scripture, depiction and reader checks, key and model list all run before `hold_fee`.
2. **Sacred guard with the setting on.**
   - Plain forms are refused: English, Roman Urdu ("Hazrat Ali ki tasveer"), Urdu, Arabic, Devanagari ("नबी मूसा की तस्वीर"), "(pbuh)", "Jibreel with wings", "God as an old man".
   - It is beaten by the quotation exemption (BLOCK 1). A bare companion name ("Portrait of Abu Bakr") is not refused by this layer, as documented.
   - It fails closed: `depiction._ready` needs the word list and Qamus. The reader raises `DepictionUnavailable` when the NLI model cannot run (tests exist for both). Scripture sources missing give `scripture_check_unavailable`, and `MIZAN_IQTIBAS=off` also fails closed.
3. **Scripture in files.**
   - Closed for decks, sheets and images (translation and transliteration views in `quotes.py`; reference anywhere in the prompt in `_named`; fail closed). I could not rerun the Iqtibas-backed probes offline; the tests in `test_finished_scripture.py` pass.
   - Not closed for sites and Writing exports (item 5).
4. **First-review findings.**
   - #1 (scripture in images and decks): closed by `quotes.py`, `_named` and fail-closed behaviour, with the gap in item 5.
   - #2 (draft served publicly): closed; drafts are served only at `/sites/preview/{id}` with an owner preview cookie (`main.py`), and a new link is issued at publish.
   - #3 (no limit on `/sites/`): closed by `_site_limited` (Wali) and ETag from the digest.
   - #4 (currency of python-docx, the OpenRouter image shape): the shape was moved to the Images API with a live model list; python-docx's health is now written up in `docs/files.md`.
   - #5 (account erasure) and #6 (fee lock): not addressed in this range; not re-checked.
5. **Measurement honesty.**
   - Order is right: `3319d60` (set + preregistration) precedes the reader in `4059b15`. The set file is unchanged since (`git log` shows one commit).
   - Three labels corrected before the commit, none after: acceptable, since the change was made before any reader existed, and it is disclosed. Caveat: the author of the set also wrote the reader, and the set was written by a model.
   - Tests: one removed, `test_without_its_word_list_nothing_is_drawn`, replaced by `test_without_the_nli_model_nothing_is_drawn`, and the sacred-guard fail-closed test is kept (`test_finished_depiction.py:125`). The removal is justified because the word list left the chain.
   - Rewritten: the deen-facet test now says the facet alone no longer refuses a picture (justified by 15 of 16 over-refusals, and scripture is still refused), and the Islam-prompt test now uses a pattern instead of "people walking to prayer" (justified by the figure rule). Neither is weakened to pass.
   - The reader tests use a fake `infer`, so they test the plumbing only. The real accuracy is only in `reader_eval`, which I could not rerun (no editions offline). The reported 62.2% and 8.6% are honestly stated in `docs/files.md:218-227`.
6. **New issues.**
   - The NLI read runs in `asyncio.to_thread` (`reader.py`), so the event loop is not blocked. About 0.56 s per prompt, up to two writings, nine hypotheses each.
   - Iqtisad: `hold_fee` comes after every refusal check, `charge()` happens once, and the provider's `usage.cost` is charged uncapped and logged.
   - Truncation bypass (item 3).

### What flips it to allow
Fix BLOCK 1 (sacred guard reads the full text, quoted names included, with tests for the four probe prompts) and BLOCK 2 (the setting text states the measured numbers). Items 3 and 5 should be fixed or explicitly accepted by the owner.
