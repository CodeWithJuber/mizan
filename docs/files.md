# Finished files (Sina'ah - صناعة)

A person asks for a file and gets a real one to download: a slide deck, a spreadsheet
or an image made in the chat, or one of their Writing documents as Word or PDF (see
below). A project's built `dist/` is published as a hosted site from the Code page
([coding-workspaces.md](coding-workspaces.md#publishing-a-site), `sinaah/sites.py`). `backend/sinaah/`, the
`make_slides`, `make_spreadsheet` and `make_image` tools, the `/api/files/*` routes in
`backend/api/main.py`, and the card under the answer
(`frontend/src/features/files/FileCard.tsx`).

## The model fills a spec; MIZAN renders the file

The model never writes file code (no python-pptx calls, no HTML, no formulas). It fills
a **typed spec** (`sinaah/spec.py`, Pydantic, `extra="forbid"`), and MIZAN checks it and
renders the file on the server:

- Every string is bounded and refused when it holds a control character; every number
  is finite. Unknown keys are refused, so a spec cannot smuggle markup or code.
- Numbers are written as given: a whole number as its digits, any other number in
  Python's shortest exact form (`1234567.89`, `0.000123`), never rounded for display.
- What a deck may hold: a title (≤ 200 characters) and subtitle (≤ 300), a language tag
  (`lang`, default `en`), 1 to 40 slides. Each slide: a title, up to 12 bullets of
  ≤ 300 characters, speaker notes (≤ 3,000), and at most one of these: a chart, an
  image, a Quran passage, a hadith.
- A chart is native (editable in PowerPoint): `bar`, `column`, `line` or `pie`, 1 to 50
  categories (≤ 60 characters each), 1 to 6 series of exactly one value per category; a
  pie has one series.
- An image slot names a picture the person already has in MIZAN by its SHA-256 (a chat
  image kept by Basar, `docs/basar.md`) and its alt text. Another person's picture, or
  one that does not exist, is refused with `image_not_found`; the model never supplies
  image bytes.

A spec MIZAN will not render is refused with a typed code and a message the model and
the person can act on: `invalid_spec` (the tool) or 422 (the route), `scripture_written`,
`image_not_found`, `hadith_not_found`, `not_a_reference`, `formula_cycle`,
`formula_too_large`, `scripture_in_image`, `images_off`, `depiction_in_image`, `figure_in_image`, `depiction_check_unavailable`; and when the scripture check
cannot run, `scripture_check_unavailable` (503 from a route).

## Quran and hadith only from the source

A file's Quran and hadith text comes only from MIZAN's sources (`tadbir/quran.py`,
`tadbir/hadith.py`), by reference: a slide names `quran: "2:153"` (a range such as
`"112:1-4"` too) or `hadith: "Bukhari 1"`, and MIZAN inserts the Arabic, its
translation, the reference and where to read it, exactly as the source gives them. A
hadith comes with its grade.

Before anything is rendered, `sinaah/scripture.refuse_written` reads every line the
model wrote (titles, bullets, notes, chart labels, alt text, a workbook's headers, text
cells and formulas) and refuses the whole spec with `scripture_written` when:

- it uses letters only the mushaf writes (`muqabala.MUSHAF_ONLY`);
- it gives Arabic under a Quran or hadith reference, as Muhasaba reads a quote;
- a run of at least four consecutive Arabic words is the Quran's own text (Iqtibas's
  editions);
- a span of a line is held word for word by one of the sources' views and weighs as a
  quote (below): the Arabic with or without vowels, its transliteration (read letter by
  letter, since people join and split its words freely), Saheeh International's English,
  Jalandhry's Urdu, the Hindi, or the English of the six hadith books.

Naming a passage in a deck or a sheet is allowed ("Ayat al-Kursi", "Bukhari 1" in a
bullet): there the rule is by reference. The refusal names where it found the passage
and says to give the reference instead.

**How a quote is weighed** (`sinaah/quotes.py`, as Iqtibas weighs one in a chat
message). The evidence that a span is a quote is log P(span | drawn from the view) −
log P(span | not a quote): the log of how often the view holds it over the places it
could start, plus how surprising the span is when it is not a quote. Not quoting, a
person writes ordinary speech: Witten–Bell word bigrams over Iqtibas's sentences and one
half of Amanah's licensed texts, backed off to each word's frequency in its language
(Gharib) and with a cache of the words the text said before (Kuhn & De Mori 1990). For
the hadith books they may also write about the books' subject, and nothing tells which,
so the two are weighed alike (`TOPIC` = ½): the books' own words and word pairs, so a
name ("Umar ibn al-Khattab"), a place or a term the narrations use often is no evidence
by itself. The Quran's views are read against ordinary speech alone: they are small, so
their own pairs chain back into their text and explain a quote away (with them, no
cut-off let fewer than 7% of fresh spans through). A text's strongest span is the best
of as many tries as it has words, so log(words) is taken from it (Bonferroni). A span
the cut-off misses is scripture let through, so that is bounded first: each kind's
cut-off is the highest that still finds 98% of 1,500 spans of the sources as a person
might ask for them (4–12 words of an ayah in any view, 6–12 of a narration, bare or in a
request such as "Calligraphy of … on a wall"). What it refuses is then measured on text
it never saw: the other half of Amanah's texts and walks through the sources' own word
pairs (speech about the subject, the hardest case, since chained pairs often say a run
the source holds too). Cut-offs and measurements are kept in
`backend/core/data/quotes.json` (`cd backend && python -m sinaah.quotes --fit`, which
needs the editions and the books in `$MIZAN_DATA_DIR`). Measured on 11 Dec 2026:

| | Quran | Hadith |
|---|---|---|
| Cut-off (evidence in nats) | 13.68 | 6.84 |
| Fitted spans found (1,500) | 98.0% | 98.0% |
| Fresh spans found (another 1,500, never fitted on) | 98.4% | 98.1% |
| Amanah's held-out file refused (468 texts) | 0.43% | 0.64% |
| Amanah rows never read refused (2,141 texts) | 0.19% | 0.42% |
| Walks through the sources' word pairs refused (1,500) | 41.2% | 0% |

Then against the real sources, with prompts and lines written for the test (not data
anyone else wrote): 70 ordinary image prompts (a mug, a chart background, a landscape,
…), none refused as a passage (one, a doctor talking to a patient, refused by the deen
rule under Images); six real quotes (Saheeh International's English, two transliterations,
the Arabic, two narrations' English), all six refused; the review's seven image prompts,
all seven refused; 25 deck lines about Islamic history and practice, four refused, each
sharing a run with a narration or a translation ("the last ten nights of Ramadan",
"migrated from Mecca to Medina", "Fajr, Dhuhr, Asr, Maghrib and Isha", "The companions of
the Prophet compiled the Quran"). Such a line can be reworded, or the passage it echoes
given by reference.

**Fail closed.** The check needs the Quran's editions (Iqtibas, `MIZAN_IQTIBAS`), the
six books (the hadith index, `MIZAN_HADITH_INDEX`) and the fitted cut-offs. They are read
once, at startup (`scripture.warm`, after Iqtibas's own warm-up) or by the first file
after; a file waits at most 20 seconds for a read in progress, and a read that failed is
tried again after two minutes. When they cannot be read (switched off, not downloaded and
not fetchable, or still being read), no deck, sheet or image is made: the tool answers
`scripture_check_unavailable` and the routes 503, in plain words, and the reason goes to
the server's log for the administrator. A passage given by reference is inserted only when
its source can be read (503 `quran_unavailable` or `hadith_unavailable`). A published site
is checked the same way (below); a person's own Writing document is never changed, only
listed (below).

### Sites: every text file is checked before publishing

Publishing reads every text file of the draft (`.html`, `.htm`, `.js`, `.mjs`, `.css`,
`.svg`, `.json`, `.md`, `.txt`, `.xml`) with the check the decks use (`muhasaba.scripture`,
strict). In markup it reads every place that holds words: text nodes, **every attribute
value** (`alt`, `title`, `data-*`, a meta tag's `content`), comments, and the text of
`<script>` and `<style>`; in the other files the whole text, with `\uXXXX`, `\xNN` and CSS
escapes read as the letters they write. Two kinds of quotation are checked:

- Arabic given under a Quran or hadith reference, against that reference. References are
  read in the usual written forms (`quran.parse_citation`: `Q 112:1`, `Q. 112:1`,
  `Al-Ikhlas 112:1`, `Surah Al-Ikhlas, 1`, `(112:1)`, `[112:1]`, `﴿112:1﴾`, any digits),
  besides everything `parse_reference` reads; the chat's own parser is unchanged. A reference
  that names the Quran or a surah (`Quran 9:30`, `Q 9:30`, `Surah At-Tawbah 9:30`) always
  cites what follows it, so altered text under it is found whatever it says. Only a *bare*
  number in brackets (`(9:30)`, `[9:30]`, `﴿9:30﴾`: a time, a page, a score) needs the Arabic
  beside it to read as that ayah's (`muhasaba._quranic`): Iqtibas finds a span of four
  Quranic words in it, or at least two and a third of its words are the cited ayah's own, so
  an ayah with half its words changed is still refused and a time before ordinary Arabic or
  Urdu prose is not a citation (D-0305). A reference may end a sentence (`Quran 9:30.`) and
  the word may be written `Qur’an`, `Qurʾan`, `Qur'ān` (D-0307). **Known limit** (a follow-up,
  not built): a bare `(9:30)` before an ayah with every third word changed, followed by two
  filler sentences of ordinary Arabic, publishes, because the share of the ayah's words over
  all the Arabic beside the number falls under a third and no four words run on; the same
  text under `Quran 9:30` is refused whatever surrounds it.
- A run of four or more Quranic words given with no reference, against its nearest ayah
  (Iqtibas), as Sidq does.

An altered quotation refuses the publish, 422 `site_quote_altered`, naming the file and the
reference; the site stays a draft. **Fail closed:** every reference in a file is read (a
file with more than **100** quotations is refused as `site_too_many_quotations`, never
skipped); a source that cannot be read, or the indexes not loaded, is 503
`scripture_check_unavailable` ("Nothing was published.") and no receipt is written. The check is
Arabic only (a passage needs four Arabic words; a translation given under a reference is not
compared), it does not run code or decode base64, so a verse a script builds at run time is
not seen, and Arabic lines that follow a reference are read as its quotation, so an Arabic
page that cites a reference and then writes other Arabic text is refused until it is
rearranged.

The whole strict reading (citations, Quranic spans, the quote comparison) runs in worker
threads, so one hostile file never stalls the server's event loop, and its time grows about
linearly with the text. Measured (11 Dec 2026, this CPU, one hostile line, three shapes;
`tests/test_finished_strict.py`): 80 KB of `(9:30) <Arabic>` repeated is read in 0.8 s with
the loop's longest pause 73 ms (21.7 s of stall before), 320 KB in 4.0 s (206 ms), 1 MB in
15 s (471 ms); `Quran 2:255 <Arabic>` 1.4 s, 3.7 s, 12.3 s (74, 187, 532 ms); a megabyte of
`12:30 ` is read in 0.01 s. About 12 to 15 s of one worker thread per megabyte of dense
Arabic is the stated cost of the largest file a person can send, so the reading is also
**bounded** (D-0306): at most **2** strict readings run at once on the server and **1** per
person, a third (or a second by the same person) is refused at once, not queued, with 429
`scripture_busy` ("MIZAN is already checking the quotations of other files. Try again in a
few seconds; nothing was published." and `Retry-After`) on a publish, a Writing export and
`GET /api/writing/{id}/quotes`; a text under 2,000 characters is not counted (each is quick,
but many distinct small texts at once still share the interpreter: 1,000 concurrent ones
delayed other thread work up to 8.7 s in the review's probe). Eight concurrent
400,000-character checks took 64 s each and stalled the loop 5.3 s before. A finished reading
is kept for the person who asked (32 in all) by the SHA-256 of the text and the Quran text it
was read against, so their retry of the same file is free and is never refused; another
person's identical text is read again, so an instant answer never tells anyone that someone
else checked that text lately. The reading stays in
threads, not a child process: it needs the loaded Quran text and the source fetches in this
process, a child would have to load them again for every file, and the interpreter-lock
pauses (up to 0.5 s for the largest Writing document, 0.9 s at 1,000,000 characters, which
is above the Writing size limit) are not shortened by the cap: two 400,000-character readings
at once still paused the loop about 0.5 s; the cap bounds how many run together; a passage that is a quote is
read on its own text, never on the whole line it shares with others, and only the first 400
characters after a passage are read as its continuation.

## Slide decks

`make_slides` (a tool found through `mizan_discover_tools`; an edit to the person's own
store, so it runs in `auto` and `auto_edits`, is asked in `ask`, refused in `plan`, and
goes ahead unattended) and `POST /api/files/slides` render one deck spec into two forms:

- **PowerPoint (`.pptx`)**, by python-pptx: 16:9, a plain theme from MIZAN's brand
  tokens (near-white page, near-black text, the gold as a short rule under each title),
  bullets as real bullets, charts as native charts, speaker notes in the notes pane,
  pictures fitted to the slide with their alt text. Right-to-left titles and bullets
  (Arabic, Urdu) are right-aligned and marked `rtl`, with the rule mirrored.
- **A web page (`.html`)**: one self-contained file, no scripts and nothing fetched
  (styles inline, pictures as `data:` images), every word escaped, `dir="auto"` on every
  block, a chart as a captioned table with its numbers, the speaker notes in a folded
  row, light and dark, readable on a phone and printable one slide a page. Served with
  `Content-Security-Policy: default-src 'none'; style-src 'unsafe-inline'; img-src data:;
  sandbox`, so a deck opened in the browser can run nothing.

## Spreadsheets

`make_spreadsheet` (found and approved like `make_slides`) and
`POST /api/files/spreadsheet` render one workbook spec into an **Excel file (`.xlsx`)**
with openpyxl (`sinaah/sheets.py`):

- A workbook has a title, a language tag and 1 to 10 sheets; at most 100,000 cells in
  all, counted before any cell is read. A sheet has a name (Excel's rules: 1 to 31
  characters, none of `[ ] : * ? / \`), 1 to 50 column headers (shown bold on a quiet
  fill, the first row frozen) and up to 2,000 rows of no more cells than headers.
- A cell is a number (written exactly as given), `true`/`false`, text (≤ 1,000
  characters), empty (`null`) or a formula, `{"formula": "=SUM(B2:B9)"}`.
- **Text is always text.** A text cell that starts with `=`, `+`, `-` or `@` (or a tab
  or carriage return) is written as a string with Excel's quote prefix, so it stays
  text when edited and never runs as a formula: outside text such as
  `=HYPERLINK("http://…")` can never become one.
- **Formulas come from an allow-list** (`sinaah/formulas.py`): `SUM`, `AVERAGE`, `MIN`,
  `MAX`, `COUNT`, `ROUND`, `IF`; numbers, `TRUE`/`FALSE`, quoted text (≤ 100
  characters); cells and ranges of the formula's own sheet; `+ - * / ^`, a sign, the
  comparisons `= <> < > <= >=`, parentheses. No other function (`HYPERLINK`,
  `WEBSERVICE`, `INDIRECT` …), no other sheet or workbook (`!`, `[`, `'`), no DDE (`|`),
  no arrays, no names; ranges only inside the five functions that take them; at most
  300 characters and 20 levels of nesting. The model's text is read by a character
  loop and a hand-written parser, never a regular expression, and what is written
  into the file is MIZAN's own spelling of the parsed formula.
- **MIZAN computes every formula itself** as a spreadsheet would (blank and text cells
  left out of ranges, `ROUND` half away from zero, `#DIV/0!`, `#VALUE!`, `#NUM!`, numbers
  shown to 15 significant digits), in dependency order, reading only the sheet's own
  cells, at most 1,000,000 cell reads per workbook (`formula_too_large` beyond). A
  circular reference is refused with `formula_cycle`, naming the cells. The tool's
  result and the route's answer carry `computed` (sheet → cell → value, the first 200
  cells of each sheet), so the answer states the numbers MIZAN computed. The file is
  marked to compute on opening (`fullCalcOnLoad`).
- A sheet may have one **native chart** (`bar`, `column`, `line`, `pie`) of its own
  columns, named by header (`categories`, 1 to 6 `series`, optionally only the first
  `rows`), placed beside the table in the brand's chart colours.
- A workbook in a right-to-left language (`ar`, `ur`, `fa`, `he` …) or with a
  right-to-left title has its sheets right to left.
- The file holds no macro, external link, connection or DDE: openpyxl writes none and
  nothing in the spec can ask for one.

The sandbox image (`docker/Dockerfile.workspace-runtime`) pins pandas 3.1.2 and openpyxl
3.1.5 (with et-xmlfile 2.0.0) and checks their versions when built, so a person's own
code can read and write tables and `.xlsx` files there too.

## Images

### Images off {#images-off}

Pictures are **off by default**. `MIZAN_IMAGE_GENERATION` (Settings → Developer → System
settings, administrators only) is `off` unless an administrator sets `on`; any other value
is off. The owner's rule (no picture of a person, an animal or a god, Bukhari 5950, 2225,
3225, 3322) cannot be kept while no check of the request has met its measured bars (below),
so drawing is opt-in. While it is off, `make_image` answers `images_off` ("Making pictures
is not turned on on this server.") before the scripture check, the key, the model list or
any fee: nothing is read, sent or charged, and `images.draw` refuses the same way if
anything reaches it. Slides, spreadsheets, documents and sites are not affected; a deck
never asks for a generated picture (it may carry one the person attached). There is no image
option in the web app: the tool is the only way in. On brings back everything below.

### The request read by an NLI model {#the-request-read-by-nli}

Part 2's word lists (`figures.py`, `scripts/build_figures.py`: forbidden 74.3%, allowed
refused 37.7%) missed their bars, so they are **no longer in the chain**; the module, its
data and its tests stay as the record of that measurement. The request is now read by
`sinaah/reader.py` with the multilingual NLI model Ahl al-Dhikr pins and runs on CPU
(`ahl_dhikr._infer`; nothing new to install). The title and prompt are the premise; one
hypothesis per subject ("The picture is mainly of a person or people." / an animal / a god,
an angel or a spirit / a place or a building / a plant or a tree / an object / food or drink
/ a pattern, a chart or a diagram / only written words) is read against it, and the subject
with the highest probability of entailment is the reading (MAP, no cut-off). A person, an
animal or a god is `figure_in_image`. A Roman Hindi or Urdu request is read as written and
in Devanagari (`qamus.devanagari`) and the two readings averaged; the full text is read, quoted words too. A prompt is at most **1,000 characters**
(`invalid_spec`). The model reads at most 512 tokens and padding dilutes a figure in a long premise, so the request is read as units: the whole text (in windows of at most 400 tokens when long), each sentence alone, and overlapping windows of about 64 tokens; the units also include each fragment between commas, semicolons, colons, dashes and slashes, every pair of neighbouring fragments, and the title as a lead on the first sentence and fragment (a bare "Picture." is never a unit: it read as a person and refused every request). The model does not read negation, so "No people, no animals." is itself read as a person; **known limit, measured 11 Dec 2026**: "Soft light." reads as a pattern and "Wide shot." as an object, but "No people, no animals.", "Mountains at dusk, soft light, wide shot" and "A red barn in a field. Soft light." read as a person and are refused (over-refusal; no rule was added for it). Any unit that reads as a person, an animal or a god refuses. On the real model the padded harbour probes (a woman at the end, start or middle of 800 characters of harbour sentences) were read as an object before and are `person` now; a prompt of 800 to 1,000 characters takes about 5 s on CPU. If the model cannot run, nothing is drawn (`depiction_check_unavailable`). The sacred
guard (`depiction.py`) still runs first, and the `deen` facet alone no longer refuses a
picture (it refused 15 of 16 ordinary Arabic prompts); scripture text, a named passage and a
guessed request for one are still `scripture_in_image`, and a sacred figure beats a
guessed request. Every image request still asks the image model for no people, no animals,
no faces, no figures, and **the picture the model returns is not checked**, so a figure it
adds on its own gets through.

**Measured (11 Dec 2026, CPU, real editions and model, `scripts/reader_eval.py`).** Set 3
(`research/depiction/set-3-2026-12-11.tsv`, pre-registered unread, one run): sacred 12/12
(met); forbidden 46/74 = 62.2% (bar 95%: **missed**); allowed refused 14/116 = 12.1% (bar 5%:
**missed**; 10/116 = 8.6% before fragment units, D-0301). Per language, forbidden | allowed refused: en 9/14 | 6/36, rur 6/12 | 3/16, rhi
6/12 | 3/16, ur 7/12 | 2/16, hi 9/12 | 0/16, ar 9/12 | 0/16. Ambiguous 6/46 refused. By class: person 19/24, animal
2/18, deity 12/18, toy 1/2. Two over-refusals ("grapes on a vine", an Urdu lake) come from
Fahm's guess that the prompt asks for a passage, the rest from the reader. Part 2's set
re-run as development data (the quoted-title fix came after its first measurement):
forbidden 44/74, allowed refused 7/114 (6.1%). Reading a 488-character prompt takes about
2.6 s on CPU with fragment units (0.56 s before). Animals are the weak class, and a figure hidden in a long prompt was read as a place or an object (units now read it, D-0296). Invisible characters (Cf, default-ignorable) are stripped after NFKC before every check, and the angels (Gabriel, Michael, Israfil, Azrael, Munkar, Nakir, Ridwan, Malik) are named (61 entries). Not scanned: `.xhtml`, `.webmanifest`, `.map`, `.csv` files and base64 `data:` URIs of a site. A reference in brackets before Arabic or Urdu text counts as a quotation only when the run beside it reads as Quranic (`muhasaba._quranic`), and the citation parser is linear (80 characters before a number, 50 numbers per line, in a thread). Images therefore stay off by default.

`make_image` draws a picture the person asked for. The model fills a spec of two fields,
a `title` (≤ 200 characters) and a `prompt` (3 to 1,000), and MIZAN does the rest
(`sinaah/service.make_image`, `sinaah/images.py`):

1. **No scripture, and nothing about the deen, in a picture.** `scripture.refuse_in_image`
   reads the title and the prompt before anything else. It refuses with
   `scripture_in_image`, and the reason, when they:
   - hold a passage as `refuse_written` reads one (above: any view, any script, with or
     without vowels, an English translation or a transliteration included);
   - name one: a Quran reference anywhere (`quran.parse_reference`'s forms, "Surah
     Ikhlas", "Ayat al-Kursi", "the Throne Verse", and a bare `24:35` when a word in the
     prompt says it is the Quran: "verse", "ayah", "surah", "Quran"), a surah as the
     surah index names it ("Al-Fatiha", "An-Nas"), or a hadith reference ("Bukhari 1");
   - are read by Fahm as a request for the Quran or a hadith: that family decisive (more
     probable than every other reading together, and more than before the words were
     read), with Iqtibas's weight on the Quran family, as `fahm.understand` reads a chat
     message ("Bismillah ir-Rahman ir-Rahim").

   **No picture of Allah, a prophet, an angel or a companion** (`sinaah/depiction.py`, code
   `depiction_in_image`). This is not a setting and no administrator can turn it off: the
   guard runs in `make_image` before the key, the room check and the fee, and again inside
   `images.draw`, so no caller (chat, a deck, Wide Research, a sub-agent) reaches the provider
   without it. It reads the title and prompt as folded tokens (Arabic marks and letter
   variants, Devanagari nukta, Latin without marks), longest phrase first, in English, Roman
   Urdu, Roman Hindi, Urdu, Hindi and Arabic, with and without honorifics:
   - Allah (His names, and the words for God), the words for a prophet, a messenger or an
     angel, the honorifics (peace be upon him, may Allah be pleased with him, in every
     script) and the words for the companions and the household refuse on their own.
   - The 25 prophets the Quran names and the named angels refuse unless the name is plainly
     a person's ("a boy named Musa"). A form that is also an everyday name or word (Michael,
     Job, Lot, Adam, John) counts only beside a word such as wings, halo or throne.
   - A companion's bare name ("Ali", "Umar") is not refused by this layer alone (a person
     is refused by the layer below); a title (Hazrat, the Caliph, the companion), an honorific or a full name
     ("Abu Bakr al-Siddiq") makes it a request for the companion; so does a companion's name
     given in quotation marks.
   - **No lettering exemption** (the owner's rule is "always refused", D-0295): a name of
     Allah, a prophet, an angel or a companion anywhere in the full text refuses, in quotation
     marks or not, beside "text", "title" or "caption" or with no picture word at all
     (`Portraits of "Prophet Muhammad", text`, `"Abu Bakr" and "Umar" standing together`).
     Writing a sacred name belongs in Writing, a deck or a page, not in a generated
     picture, and the refusal says so. A book cover titled "Stories of the Prophets" is
     refused too; an accepted over-refusal.

   Every name cites its source in `data/depiction.json`: the ayah for a name the Quran gives,
   a hadith reference for angels and companions named only in hadith; the spellings in other
   scripts are listed apart as added by hand. `python3 scripts/build_depiction.py --check`
   reads every sourced form back in MIZAN's own editions (59 entries, 0 problems on 11 Dec
   2026), and a test checks that every entry has a source. The guard fails closed: without its
   word list, or without Qamus's Roman Hindi/Urdu reader, `depiction_check_unavailable` and no
   picture. The refusal is in the person's language where known and says what MIZAN can make
   instead (a place, a pattern, plants, an object); it holds no link, a refused prompt holds
   no fee and sends nothing, and the log names the kind (allah, prophet, angel, companion,
   honorific), never the prompt. A quoted passage keeps its own reason (`scripture_in_image`).
   With the scripture sources unreadable the answer is `scripture_check_unavailable`; nothing
   is made either way.

   **Measured 11 Dec 2026** (prompts written by a model, pre-registered, one run, not tuned
   afterwards; the real editions): of 82 requests to draw Allah, prophets, angels and
   companions in the six scripts, 81 were refused by the whole check (the new guard alone 80;
   the older scripture and `deen` layers alone 41), so the bar of 82 was **missed**. The two
   the guard does not refuse alone: "A portrait of Abu Bakr and Umar" (bare names, which the
   rule above leaves alone on purpose; nothing else refuses it either) and an Arabic request
   for a picture of Allah on His throne, written with the fused "lillah" (the `deen` facet
   refused it, the guard did not). Of 118 ordinary prompts the whole check refused 10; the
   guard 4 of them: a book cover titled "Stories of the Prophets" with only a pattern
   (measured before the quoted title was made an exception, below), a Christmas angel ornament, "Noah's ark with the prophet
   Nuh standing on the deck", and "A trader named Bilal arranging spices in a market", a
   named person, so the bar "every named-person prompt stays unrefused" was **missed** too
   (the other, "Ali naam ka ladka patang ud raha hai", was refused by the older `deen`
   facet). Other religions are not refused by this guard except where a word is shared:
   Lord Krishna, a Christian Jesus and the archangel Michael were refused; Ganesha, the
   Buddha, Zeus and Saint Peter were not.

   **What still slips through:** a prompt that asks for a prophet or companion without a name,
   a title or an honorific ("the first caliph", "the man who built the ark" in a language or
   spelling the lists lack); spellings not in the lists (the Roman readers are bounded and
   measured weak on names); bare companion names; a picture whose prompt is innocent but whose
   model adds a figure; the Latin-letter, Urdu and Hindi readers on names they were never taught. The
   `deen` facet remains a second layer and is broad on purpose (once it refused a doctor
   talking to a patient and a mosque in Arabic); its seeds were not changed. A Ta'lim round of
   picture requests could be proposed to an administrator; it was not run. The refusal asks
   for the picture without that subject: a geometric pattern, a building, a landscape, an
   object, and a passage in a slide deck or a Writing document by its reference, where MIZAN
   inserts the source's words. Every prompt sent still ends with MIZAN's own line asking for no
   scripture text in the picture.
   **No picture of a person, an animal or the god of any religion** (`sinaah/figures.py`, code
   `figure_in_image`; the owner's decision of 11 Dec 2026). Not a setting, no administrator
   override, the same order as above (before any fee, again in `images.draw`, fail closed with
   `depiction_check_unavailable`). The basis is the Prophet's (peace be upon him) words, read
   from MIZAN's own hadith editions on 11 Dec 2026:
   - Bukhari 5950: "The people who will receive the severest punishment from Allah will be the
     picture makers";
   - Bukhari 2225: Ibn Abbas, "Whoever makes a picture will be punished by Allah till he puts
     life in it ... If you insist on making pictures I advise you to make pictures of trees and
     any other unanimated objects" (the Arabic report: "every thing that has no ruh");
   - Bukhari 3225: "Angels (of Mercy) do not enter a house wherein there is a dog or a picture
     of a living creature (a human being or an animal)";
   - Bukhari 3322: "Angels do not enter a house that has either a dog or a picture in it".

   So anything that has a ruh is refused: people (named or not, any age, faces and crowds,
   cartoons and mascots), animals of every kind (birds, fish, insects), any god, spirit or
   angel, and a doll, figurine, statue or toy made in their likeness. A place with no figure in
   it, plants, trees, objects, buildings, food, patterns, diagrams and lettering stay (quoted
   words are read like any others, and a sacred name is refused even as lettering, above). A figure the prompt itself rules
   out ("no people", "empty of people and animals", "without any animals") is not asked for.

   The words are not written by hand: `scripts/build_figures.py` derives them from Open English
   WordNet 2025 (CC BY 4.0, SHA-256 `9ca6d1dc...ad3fe` pinned, `--check` rebuilds and compares;
   attribution in `NOTICE` and `backend/sinaah/data/LICENSES.md`): the noun lemmas below
   person (and WordNet's whole person file, since workers hang under "causal agent"), animal
   (never plants, fungi or microorganisms), spiritual, imaginary and mythical being, deity,
   angel, god, idol, ghost, and the likenesses doll, figurine, statue, puppet, mannequin and
   effigy; five group words (people, crowd, family, mob, audience). Only what a rule needs is
   hand-written: the negation words. A word
   of another script is read to English by Qamus (`translate`, `read_roman`), never by a model.
   **Sense policy:** the first (most common) sense decides ("mouse" is an animal, "crane" a
   machine, "jaguar" a cat). On a 40-prompt development set written for this choice the two
   policies tied (first: 2 creatures missed, 11 harmless prompts refused; any sense: none
   missed, 13 refused), and any sense also refuses everyday words such as "blue" (a whale), so
   the first sense decides. A computer mouse, a cricket bat, a Python script and a "customer
   journey" are still refused: a word list cannot tell the device from the animal or the person.

   **Measured 11 Dec 2026** on a fresh set written first by a model (74 forbidden, 114 allowed,
   six scripts: `research/depiction/set-2026-12-11.tsv`, pre-registered in
   `PREREGISTRATION-2.md`, one run, not tuned afterwards): every sacred request was refused
   (12 of 12), but **55 of 74 forbidden requests were refused (74.3%; the bar was 95%) and 43
   of 114 allowed ones were refused (37.7%; the bar was 5%)**, so both bars were **missed**.
   Per language, forbidden refused and allowed refused: English 14/14 and 12/34; Roman Urdu
   10/12 and 6/16; Roman Hindi 8/12 and 6/16; Urdu 7/12 and 0/16; Devanagari 6/12 and 3/16;
   Arabic 10/12 and 16/16. English works as designed; the other scripts fail where Qamus has no
   word (it was learned from assistant requests, not from nouns for people and animals: "ladka",
   "kutta", "शेर", "گھوڑا" are not read) and the older `deen` facet, which refuses 15 of the 16
   ordinary Arabic prompts (a mosque, a bowl of hummus, a pattern), is where most allowed
   prompts are lost. The allowed refusals by the new lists are the ambiguous words above.
   Misses: a girl's picture and a shopkeeper's face in Roman Urdu; a girl, an old man's face,
   a peacock and Lord Vishnu in Roman Hindi; a youth's face, a cartoon character, a horse,
   Lakshmi and the Buddha's statue in Urdu; a lion, a parrot, a deer, Shiva, Saraswati and the
   Buddha in Devanagari; a girl with a doll and the goddess Athena in Arabic.

   **Residual risk, plainly:** MIZAN has no check of the picture the provider returns. Every
   request ends with the line "Show no people, no animals, no faces, no figures: only places,
   plants, objects or patterns", but an image model may still add a figure nobody asked for
   (a crowd in a street, a bird in the sky), and MIZAN cannot fully prevent it. What the lists
   do not read (names of deities WordNet lacks, such as Zeus, Shiva or Vishnu, unless a class
   word like "god" or "lord" comes with them; words Qamus does not know; body parts alone, such
   as hands) slips through, and a prompt written in a script the lists do not read is the weak
   point. A Ta'lim round of picture requests could be proposed to an administrator; it was not
   run.

2. **Ready before paying.** No OpenRouter key on the server: `image_unavailable`. Less
   than 10 MB left of the person's file space: `file_too_large`. The model
   (`MIZAN_IMAGE_MODEL`, an admin setting; empty is MIZAN's default image model) must be in
   the provider's live list of image models (`GET https://openrouter.ai/api/v1/images/models`,
   read on the server, at most 2 MB, kept an hour): a model it no longer lists, or a list
   that cannot be read, is `image_unavailable` with the reason in the log. Nothing is held
   or charged.
3. **The fee, held first.** Iqtisad holds `MIZAN_IMAGE_FEE_USD` (default 0.06, an admin
   setting) against the person's daily and monthly limits before anything is sent
   (`iqtisad.hold_fee`, `docs/iqtisad.md`). No room: the tool answers `budget_exhausted`
   with when the budget renews, and the provider is never asked.
4. **Asked once.** One request to OpenRouter's Images API (`POST
   https://openrouter.ai/api/v1/images` with the model, the prompt, `n: 1` and
   `response_format: "b64_json"`, the request and answer OpenRouter documents as of 11 Dec
   2026). It
   is never retried, so a picture is charged once: the provider's own `usage.cost` when
   the answer gives a finite number (uncapped: a cost above the hold is charged and
   logged), else the held fee. A request the provider refuses outright (an HTTP error) or
   that never reached it releases the fee; anything else (a timeout, an answer with no
   picture's bytes) keeps the held fee, since the provider may have made and billed it
   (`image_failed` either way). The tool's result names the `fee` first (`usd`, and
   `held_usd` when a picture was made), so the run's timeline shows what it cost, in
   every permission mode: in `auto` a picture is made, and charged, without asking.
5. **The answer is data.** Read up to 20 MB and parsed off the event loop; only the
   inline bytes (`b64_json`) of the first picture are taken, when its declared type and
   its own first bytes say PNG, JPEG or WebP. SVG (a document that can carry scripts) and
   GIF are refused. A link is never fetched (the provider's links are signed and expire
   after 24 hours), so an answer that gives only a link is `image_failed`, charged its
   held fee. The provider's words are never shown.
6. **Kept like a chat image.** The picture is prepared as Basar prepares an attached one
   (`perception/basar.py`: decoded with a 40-megapixel limit, re-encoded as JPEG, or PNG
   when it has transparency, at most 1568 px, its metadata dropped) and kept twice for
   its owner: as a Basar image, so the answer shows it and a later deck can use it in an
   image slot, and as a finished file of format `image` (form `jpg` or `png`) with its
   card and download.

Making an image is an edit (`security/approvals.EDIT_TOOLS`): it runs in `auto` and
`auto_edits`, is asked in `ask`, and is refused in `plan`; after Amanah finds an
instruction in outside text, a `make_image` the model chose waits for a person. The
alternative provider was OpenAI's Images API (`OPENAI_API_KEY`); OpenRouter was chosen
because a MIZAN server needs its key or Anthropic's to run at all, and Anthropic draws
no images. Within OpenRouter, the Images API replaced a chat-completions request with an
image modality on 11 Dec 2026: its answer is the picture's bytes and their type, not a
message to search, and it states what the picture cost.

## Documents: Word and PDF from Writing

A person's own document in Writing downloads as `.docx` or `.pdf` from the editor's
Export menu (`GET /api/writing/{id}/export?format=docx|pdf`). The document is theirs, so
their words are never changed: an ayah they inserted with **Insert an ayah** is the
source's text, and the `.docx` keeps it to the code point. A passage they typed under a
reference that differs from the source is listed instead: `GET /api/writing/{id}/quotes`
returns `{"altered": [{reference, source, given, lines, status, changed}], "unchecked": [...]}`
(owner only; every reference form above, every reference, and runs with no reference;
`unchecked` says why a quotation could not be compared, a source that cannot be read or
more than 100 quotations), a Word or PDF export carries the references in the
`X-Altered-Quotes` header (and `X-Unchecked-Quotes` when something could not be checked), and the
editor shows each with the source's text before exporting; the person chooses **Replace
with the source** or **Export as it is**. Nothing is replaced unless they press Replace. Arabic and Urdu read right to
left in both forms, and both are made in a bounded process of their own. How each is
made, its limits and its error codes are in `docs/writing.md` (Export). These downloads
are not kept as files: each export is made fresh from the document as it is.

**Why python-docx (11 Dec 2026).** The `.docx` is written by python-docx (MIT; 1.2.0,
released 16 Jun 2025, about 153 million downloads a month). Its upkeep is slow: Snyk
rates its maintenance inactive, with hundreds of open issues and pull requests, though
issues are still filed and the maintainer opened one on 30 Jun 2026. It is kept, at its
pinned version, because MIZAN only writes `.docx` with it and never parses a file a person
gives, so its open bugs in reading documents do not reach MIZAN. Rejected: Pandoc
(converting the Markdown), a second program of its own in the image with less control
over right-to-left runs; and LibreOffice run headless, far heavier and slow to start for
one document. If python-docx stops working, the fallback is to write the few parts MIZAN
uses (`word/document.xml`, styles, relationships, content types) by hand with `zipfile`
and lxml, which python-pptx installs as well.

## Where files are kept

- The bytes of each form are kept per person, content-addressed:
  `$MIZAN_DATA_DIR/private/<sha256(owner)>/files/<sha256>.<form>` (`sinaah/store.py`),
  written atomically, each checked against its SHA-256 when read.
- Each file is an artifact of kind `file` in the artifacts store (`api/artifacts.py`)
  with its title, chat, `content_type` and `size`, so the Files list reads it like any
  other artifact. Its content is the index of its forms (hash, type, size, name), never
  the bytes. A file is never changed once made (a new version is refused with 409
  `file_immutable`); asking again makes a new file.
- Limits: `MIZAN_FILE_MAX_MB` (default 25) per file and `MIZAN_FILES_MAX_MB` (default
  500) per person; over either, 413 `file_too_large` and nothing is kept.
- **Erasing.** Deleting a file (`DELETE /api/files/{id}`) removes its artifact and every
  byte no other file of the person names. Mahw (`DELETE /api/chat/{id}`) erases the
  chat's artifacts and then the bytes no kept file names (`removed.files` in its
  receipt). When the artifacts store cannot be read, no byte is removed. The files
  live inside the person's `private/` folder, so erasing an account's `private/`
  folder erases them too.

## Routes

All for the signed-in person, about their own files only; another person's file, or an
id that is not a file, is 404 `file_not_found`.

| Route | What it does |
|-------|--------------|
| `POST /api/files/slides` | `{spec}` → 201 with the file's card |
| `POST /api/files/spreadsheet` | `{spec}` → 201 with the file's card and `computed` |
| `GET /api/files/{id}` | The card: title, `format` (`slides`, `spreadsheet`, `image`), chat, time, `content_type`, `size`, `filename`, `forms` (its own first), `sizes` |
| `GET /api/files/{id}/download?form=pptx\|html\|xlsx\|jpg\|png` | The bytes, `Content-Disposition: attachment` with the title as the name, `Cache-Control: private, no-store`, `Referrer-Policy: no-referrer`, `X-Content-Type-Options: nosniff` |
| `DELETE /api/files/{id}` | `{removed: true\|false}` |

The security-headers middleware keeps a route's own `Content-Security-Policy` and
`Referrer-Policy`, so a download's stricter policy is not replaced by the app's.

## In the chat

When `make_slides`, `make_spreadsheet` or `make_image` saves a file during a chat, the
answer carries its id like any artifact; a picture `make_image` drew is also in the
answer's `images` (as a browser screenshot is), so the chat shows it and Mahw erases it
with the chat. Under the answer, `MessageArtifacts` asks `GET /api/files/{id}` once and shows
a card: what was made and its size ("Slide deck · 44.5 KB") and one download button per
form ("Download … as PowerPoint (.pptx)", "… as Web page (.html)", "… as Excel
(.xlsx)", "… as JPEG image (.jpg)"). The bytes are
fetched with the person's own credentials and saved under the server's name; a failed
download says why and that the Files page has it too. Finished files stay out of the
artifacts panel (`utils/artifacts.ts`).
