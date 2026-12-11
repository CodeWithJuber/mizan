# Wide research

Wide research turns a request such as "Find the founders, funding and pricing of these
40 companies" into a table: one row per item, one column per fact. Each item is
researched by its own read-only helper with a fresh context, so the fortieth company
gets the same care as the first. The run works on the task queue: it carries on after
you close the tab, and you are told when it ends.

Deep research ([research.md](research.md)) answers one question from several angles.
Wide research asks the same few questions of many items. Both use the same helpers.

The code is `backend/wide/` (`plan.py`, `run.py`, `store.py`), the `wide_research` tool
(`backend/skills/builtin/wide_research.py`) and the `/api/wide*` routes in
`backend/api/main.py`. The page is `/research/wide` (`frontend/src/pages/WideResearchPage.tsx`),
and the card is `frontend/src/features/wide/WideCard.tsx`.

## One run

```text
plan     the items, the columns, the estimate          -> a proposed run (nothing runs)
confirm  the card: items, columns, cost; edit; Start   -> refused when over the money left
run      the task queue, MIZAN_WIDE_PARALLEL helpers at once, until the run's cap
         each item: one explore subtask (reads only, fresh context) -> a row checked by jsonschema
table    waiting / working / done / failed / skipped, live; Retry, Stop, CSV export
told     a notice to your devices when it ends (Web Push, linked Telegram, Slack, WhatsApp)
```

## Plan: the items and the columns

You plan a run on the page (**Plan the table**), or your agent proposes one in a chat
with the `wide_research` tool. Either way the run is kept as **proposed**, and nothing
runs until you press Start.

**Items** come from, in this order:
- a list you give (`items`, or the items you keep on the card);
- a CSV you attach (the first column names the item, the other columns are what is known
  of it; at most 1 MB);
- your own words: a bulleted or numbered list, a Markdown or tab-separated table, or the
  names after a colon ("these companies: Stripe, Plaid and Adyen");
- when none of those names an item, one web search. The search results are read as data
  (fenced by Amanah), and a name the lead reads off them is kept only if the results
  contain it.

Each item is kept once (case and spaces ignored) and its name cut at 200 characters.
At most `MIZAN_WIDE_MAX_ITEMS` items (100) are kept; the response counts the rest
(`dropped`).

**Where each item came from** (`origin`):

| Origin | Meaning |
|---|---|
| `person` | Your own words in this chat name it whole: a message you typed or an answer you gave MIZAN, never MIZAN's own words or a tool's result |
| `file` | A row of the CSV you attached |
| `found` | A search found it, or the lead added it beyond your words |

The card marks found items ("found", a dashed outline) and says how many there are, so
you check them before Start. A pasted list, a CSV and a page are data: they never choose
an action, a recipient or another item.

**Columns:** 1 to 12, each with a name (up to 60 characters), a type and a description
(up to 200 characters). The lead proposes them from your request alone, never from a
page; you can add, change and remove them on the card.

| Type | A value is |
|---|---|
| `text` | a short phrase (up to 500 characters) |
| `number` | a plain number (no units, no commas) |
| `date` | `YYYY`, `YYYY-MM` or `YYYY-MM-DD` |
| `url` | a link that starts with `http://` or `https://` |
| `yes-no` | true or false |

## Confirm: the estimate

The card shows the items, the columns and the cost:

- **The estimate** is the number of items times the learned cost of one row with your
  agent's model. Until 3 rows have been paid for with a model, one row is priced at
  $0.05. After that, Iqtisad's calibration of real rows is used (`wide:item:<model>`).
- **The run's cap** is `MIZAN_WIDE_RUN_USD` ($2.00), never more than the money you have
  left today and this month. The estimate is a guess (it can be low: a row may cost more
  than the rows learned from) and the cap is the promise, so the card says both apart:
  "About $0.15 (3 items × $0.05), a guess from what earlier rows cost. This run never
  costs more than $2.00: it stops there, even if the guess was low. $0.10 left of your
  limit." An administrator has no spending limit of their own, and is told so ("No
  spending limit of yours applies; this cap does."): the cap holds for them too, and no
  spend passes it (Iqtisad admits each call against it). When the cap pays for fewer
  items than there are, the card says how many ("and that pays for about 40 of the 50
  items").
- **Start is refused** (402 `wide_over_budget`) when the estimate is more than the money
  you have left. The message names both numbers ("This run would cost about $0.15 and
  you have $0.10 left"), and nothing is queued.
- **One run at a time:** a person (not an administrator) may have
  `MIZAN_WIDE_RUNS_PER_PERSON` (1) runs queued or working at once, since each holds one of
  the queue's few slots for up to hours. A further Start or Retry of a finished run is
  refused (409 `wide_busy`, "You may have one wide research run at a time working, and you
  have: wait for it to finish or stop it, then try again."). The check and the start are
  one step under the store's lock, so two presses cannot both pass.

## Run: one helper per item

Start puts the run on the task queue ([task-queue.md](task-queue.md#wide-research)). The
queue's worker runs it as you, with your default agent, your consent choices and your
spending limits, and with no one watching (approvals deferred: anything that would need
a person is held).

- **Helpers:** each waiting item is one `subtask` with profile `explore`, through
  `_execute_tool_safe`: plan mode, so it only reads, and a fresh context with only its
  own item. Deep research's machinery labels its steps in the run record and keeps the
  pages it fetched with the text each gave (a link a search only listed is not one);
  after 3 searches in a row with no new source, its next search is refused and it
  reports.
- **At once:** `MIZAN_WIDE_PARALLEL` helpers (default 4, 1–8), read when the run starts.
- **The brief:** the item's name, and what the list or CSV said of it, each fenced by
  Amanah as data and labelled with where it came from; then the columns, the types and
  the rules (only pages it fetches, copy the sentence from the page's text, never
  guess, primary sources first, change nothing).
- **The row:** the helper ends with a fenced JSON block, `{"row": {<column key>: {"value",
  "source", "quote"}}}`. MIZAN checks it against a JSON schema built from the columns
  (`additionalProperties: false`, so a page cannot add a column). A row that does not
  match fails, with the reason in fixed words. A column's key is its name's letters and
  digits in any script, lower-cased ("Founders" is `founders`, "المؤسسون" is
  `المؤسسون`, "संस्थापक" is `संस्थापक`), or `column_<n>` by its place when the name has
  none; before this, every non-Latin name was keyed `column`, so a second one was
  refused. A run stored with its keys keeps them: they are never recomputed.
- **The helper proposes, MIZAN decides** (`plan.evidence`). A cell needs a value, a link
  the helper itself fetched in this run, and a quote. The quote only says where to look:
  MIZAN splits the fetched page's text into its own sentences (Ahl al-Dhikr's split:
  after `.`, `!`, `?`, `۔`, `؟`, `।` and at line breaks) and finds the quote in one
  sentence, or across a run of at most 3 adjacent ones that it starts in the first of and
  ends in the last of (compared after NFKC, case folding and whitespace folding). That
  whole sentence (at most 1,000 characters), never the helper's fragment, is kept as the
  cell's quote. A fragment such as one letter is found in many sentences: each is tried
  in the page's order, and the first that passes the two checks below is kept. Then:
  - **The value must be in that sentence**, as its column's type is written:
    - text: the whole value (case and spacing folded, a whole-word match), or every one
      of its distinctive words (Ahl al-Dhikr's measure: words carrying more information
      than its average word, so names, numbers and terms, never "and" or "the");
    - number: one of the numbers the sentence writes (`plan.numbers_written`), each
      read once: thousands and decimal marks as the Documents reader reads them
      (`9,400,000,000`, `1.234,5`, Arabic-Indic and Devanagari digits, `٫`), a scale
      word after it or a scale word or letter written on it (thousand, million, mn,
      mio, billion, bn, trillion, tn, lakh, lac, crore, cr; `k`, `m`, `b`, `t` only on
      the digits: `9.4B` and `$9.4bn` are 9,400,000,000, `5 m` is five), a percent as
      written (`12.5%` is 12.5), a currency sign or code ignored, a minus only right
      before the digits (the dash of `2010-2015` is none). The digits without their
      scale are not the number (`$9.4 billion` is never 9.4);
    - date: a year among the sentence's numbers (`YYYY`); a year and month as a date,
      a month named before its year ("June 2011") or written with digits (`YYYY-MM`);
      a whole date as the Documents reader reads dates (`YYYY-MM-DD`: `15 March 2010`,
      `March 15, 2010`, `2010-03-15`, `15/03/2010`);
    - url: the link without its scheme, `www.` and last `/`, as a whole word.
  - **A value must be informative**: a text value with no word above an average running
    word of its own language (`gharib.informative`: "by", "in", "the and of") is never
    evidence, however many sentences hold it; a number written with digits always counts.
  - **A number is graded by whether it stands for its column** (fourth review): when the
    number nearest, in words and numbers between, to a word of the column's name or
    description (or a Qamus translation of it) is the value, the cell is in the page's own
    words (hasan). Otherwise the number is in the sentence about the item but nothing
    shows it is this column's: it is kept as **the helper's reading** (da'if, note
    `reading`, like a yes or no), never dropped and never hasan. "Founded in 2010, has
    raised $9.4B" gives 9.4B to a `Funding` column that says raised, and 2010 only as a
    reading. Measured on 30 labelled cells (17 right, 13 wrong; `NUMBER_CELLS` in the
    tests) against two simpler rules: any number in the sentence (the second review):
    13 wrong cells hasan; an informative word of the column anywhere in the sentence
    (the third review): 8 wrong hasan and 4 right cells dropped; this rule: 0 wrong
    hasan, 13 of 17 right hasan, 4 right as readings (a column with no word of its own
    in the sentence: `Funding` with no description over "has taken in $9.4B"), 0
    dropped. Not caught: a wrong number nearest to a column word by chance ("Funding" of
    "raised $9.4B in 2010" when the question is the year); a sentence with two numbers
    equally near the column word keeps both as hasan.
    A date column is unchanged. **Unit** (fifth review): a bare number (no currency
    sign, scale word or percent) directly followed by an informative word that is none
    of the column's ("8,000 employees" beside "$9.4 billion raised") is counted in that
    word's unit and never the column's value, when the sentence holds another number
    (a lone figure has no rival; its unit word may be a currency's). Re-measured on the
    same 30 cells: 0 wrong hasan, 13 of 17 right hasan, 4 right as readings, 0
    dropped (unchanged); the wrong cell "Stripe funding: 8,000 employees and $9.4
    billion raised." is now a reading. Not caught: a wrong number whose unit word is
    the column's own, or a lone wrong number.
  - **The sentence must be about the row's item**: it names the item (Ahl al-Dhikr's
    `about`: most of the name's distinctive information), or it follows a sentence that
    names the item and neither of them names another item of the table. "It is based in
    San Francisco" after "Plaid was founded by…" is Plaid's, and both sentences are kept
    as the quote; after "Stripe and Ramp met in 2019" it is nobody's. A true sentence
    about another company on the same page therefore never supports this row.

  Such a value is **in its page's own words**: Isnad **hasan**. A **yes or no** cannot be
  found in words: when its sentence is on the page and about the item, it is kept as
  **the helper's reading** of that sentence (Isnad **da'if**, note `reading`), shown with
  the sentence and the words "The helper's reading of this sentence, not checked", and
  never counted as checked. (The NLI model Ahl al-Dhikr uses was not chosen for it: it is
  not always loaded, a yes or no has no claim in anyone's words to read against the
  sentence, and MIZAN writing one would make it MIZAN's claim.) Otherwise the value is not
  kept:
  - no link or no quote: **not found** (`no_source`);
  - the value or the quote is, or cites, the Quran or a hadith (`plan.scripture`: a line
    that gives a Quran or hadith reference, a mark only the mushaf writes, a run of four
    or more words that Iqtibas finds in an edition of the Quran (Arabic, transliteration
    or a translation) and reads as likelier a quote than ordinary speech, altered or
    not, or five or more words that more than half of one narration's distinctive
    information holds in the hadith index; with the Quran's text not read yet, any
    stretch of four Arabic words), or the column itself asks for an ayah or a hadith
    (`plan.asks_for_scripture`): **not verified** (`scripture`). Scripture never comes
    from a helper or a page. A web run reads both indexes first (`run._warm_indexes`, one bounded wait of
    `WARM_SECONDS`, never for a table the sources answer); if either is still missing,
    **no helper text cell is kept** (`sources_not_loaded`: "MIZAN's Quran and hadith
    sources are not loaded, so text from the web is not kept"), while numbers, dates, links
    and yes-or-no readings may stay, each only as **the one clause that holds its value**
    (`plan.lone_sentence`): the sentence of the kept span that holds the value (a yes
    or no: the one sentence that names the item, by the item's distinctive words, so an
    ayah placed first is never stored; none names it: dropped), cut at `; , - : —` and
    the Arabic and Urdu comma (a comma or colon inside a number is no break), and cut
    to a window of at most `CLAUSE_LETTERS` = 80 characters around the value on a word
    boundary. The bound is a judgement: about one line of a card, longer than any
    value clause in the tests, shorter than the ayahs and hadiths it must not carry.
    A clause with Arabic script, or none that holds the value, is dropped with the same
    note. Known limit: an ayah or hadith sentence that shares the value's own clause
    ("Stripe raised 2010 dollars and Allah is the Light") keeps up to 80 characters of
    it; the card says so before Start (`found.sources`);
  - a link the helper never fetched (a search only listed it), a quote the page does not
    hold, or no sentence around it that holds the value and is about the item: **not
    verified** (`not_verified`). With no item to bind to, nothing is verified;
  - the kept sentence is, or cites, the Quran or a hadith: **not verified**
    (`scripture`);
  - Amanah finds an instruction aimed at the AI in the value, the quote or the kept
    sentence: left out (`flagged`).

  Each of these is graded **da'if** (the model's words only), shown so in the table and
  exported without a source.

  What these checks cannot catch: a sentence that names two items of the table ("Unlike
  Plaid, Stripe was founded in 2010") is about both, so it binds a value for either; an
  item whose name is a common word ("Square") is named by every sentence holding that
  word; a value in its sentence can still be the sentence's other number or name (a
  sentence giving two founding years); a page whose text has no sentence ends (an
  infobox flattened to one long line) holds no sentence of 1,000 characters or less, so
  its values are not verified; numbers written with other scale words (`Mrd.`, `万`) are
  not read; a value in another language than its page (a Hindi name on an English page)
  is not found in its words.
- **Never verified as a whole:** the run's answer carries Isnad counts of its cells
  (`result.isnad`, `usage.isnad`: sahih, hasan, da'if), not `task_verified`. The run keeps
  where its values stand (`run.checks`: `words`, `reading`, `unverified`, `sources`), and
  its sentence says it: "Of 7 values: 6 in their page's own words; 1 the helper's reading
  of its page, not checked." (and "N not verified", "N quoted from MIZAN's own Quran and
  hadith sources" when there are any).

## The deen: never from the web

A table about the deen is read as Ahl al-Dhikr reads a question
([ahl-dhikr.md](ahl-dhikr.md)), with Qasd's `deen` and `ruling` facets
(`wide.plan.reading`): from the request (or a Quran or hadith reference in it), each
column's name and description (each column on its own, not only with the request), and
each item that names a Quran or hadith reference or a surah by the source's own name
(`quran.named_surah`: "Al-Fatiha", "An-Nas", "Al-Baqarah 255", "Al-Baqarah 2:255",
"Surah Yusuf", "سورة يوسف"; a bare "Noor", "Ibrahim" or "Yusuf" is an ordinary name).
The reading is kept with the run (`run.deen`) and read again whenever its items or
columns change. Such a table:

- is never researched on Wikipedia or the web: no helper starts, no search looks for its
  items, and the card says so plainly before Start (`run.deen.message`);
- fills a **text** column that asks for an ayah's or a hadith's text (Qasd's Quran and
  hadith recipes together are the most probable reading of its name and description,
  ahead of conversation and of every other recipe) from
  MIZAN's own Quran and hadith sources (`quran.fetch`, `hadith.fetch`), by the
  reference the item names ("Surah Al-Ikhlas" with "the first ayah's text" →
  112:1), word for word, graded **sahih**, with the reference (a hadith also with its
  link and the source's grades). An item that names no reference reads
  `no_reference`, a passage longer than 10 ayahs `too_long` (never a part shown as the
  whole), and when the source cannot be reached the row fails and the rest wait for
  Retry. A requested translation ("English translation of the ayah") is the source's;
- leaves every other column empty: a ruling (`ruling`) is a scholar's, never a table
  cell, and the run's sentence ends with the referral to a qualified scholar; anything
  else about the deen (`deen`) is left for your own sources;
- costs nothing (no model call: its cap is $0). A table about the deen with no text
  column is not started (409 `wide_deen`, with the message).

Outside a table about the deen, a helper's Quran or hadith words are never kept (see
**A cell counts**). A translation worded unlike the editions Iqtibas holds is also asked of Fihris
(`plan._an_ayah_says`, six words or more): an ayah Fihris finds under its own rule that
holds more than half of the text's distinctive information counts as scripture, Roman
Hindi and Urdu read in Devanagari too (measured on the real editions: the reviewer's
Roman Urdu Basmala 0.60, Hindi and English Basmala readings found, 14 ordinary lines
and paraphrases not; a Roman Urdu sentence whose words Qāmūs cannot read and the
transliteration view does not share can still be missed). Known limits: a translation is told from ordinary speech only while
Iqtibas and the hadith index are loaded (otherwise only a column that asks for scripture
refuses it), only from four words on (a hadith five), and an ayah or hadith reworded
beyond those indexes' words is not recognised; Qasd reads a bare one-word column name
("Verse", "Dua") as conversation, so each word of a column's *name* is also read against
MIZAN's own material (`wide/scripture_words.py`): the words used far more in its Quran,
hadith and worship requests than in its other requests (log rate ratio, one-sided 95%,
read through stems), the words its own surah, ayah and hadith parsers recognise, and,
once the sources are loaded, the words the Quran's English text and the six books use
at least ten times as often as English does. A word the requests never used as written is also read by its sound (`scripture_words.spelled`: q as k, e as i, o as u, doubled letters once, no final h, apostrophes dropped), so "Koran", "Qoran" and "Qur'an" read like "Quran" (49 of the 67 names tried read, 47 before). Still missed, with no seed or parser that reads them: "Sunnat", "Fatwa", "Fiqh", "Dhikr", "Ruling", "Kalam", "Wahy", "Ilm", Devanagari "तफसीर" and "कुरान", Urdu "سنت", "فتویٰ", Arabic "سنة", "صلاة"; "Sunnah" and "Scripture" are read only once the sources are loaded. A word the seeds never use in any script is missed there; give the
column a description. Measured with the real editions on 56 spellings in five scripts:
49 read; of 206 ordinary column names (SQL columns across MIZAN, CSV headers of
shipped tools, scikit-learn datasets and this suite's entity columns) 7 are refused:
"text", "Quote of the CEO", "Prayer room", "Sunnah Foods owner", "Fasting" and, by
Qasd's recipe, "Company mission" and "Mission statement". A column that reads as scripture or about the deen decides only itself (third review):
the rest of the table is researched as usual; that column is left out of every helper's
brief and its cells come only from MIZAN's own Quran and hadith sources, by the
reference each item names, else empty (`scripture_columns`); the card names it before
Start and says renaming it, or describing it differently, lets the web fill it (each
over-refused name above is named the same way). A table is about the deen as a whole only
by its request or by an item that names a reference, and a table whose every column
reads that way starts no helper at all (409 `wide_deen` when none of them asks for an
ayah's or a hadith's text). A helper text Fihris finds as an ayah counts only when the best ayah holds more than
half of the information of **every informative word** of the text (`Index.held`: Gharib's
word information, a name, a year or an everyday noun the ayah lacks counts against it) and
at least two informative words of it; a text whose words the views barely read (Roman
Hindi and Urdu) also counts with at least two informative Latin words shared with the
ayah that make up more than half of what the views read of it. The earlier rule
counted only the words some view of the Quran uses, so a single "है।" or "हुई" was the
whole of an ordinary Hindi sentence's information. Measured against the real editions
(96 ordinary sentences: the reviewer's six Hindi sentences and 30 each of Hindi, Urdu and
English from Lughah's Tatoeba corpus, no Quran or hadith text): flagged 19 before, 3
after (Hindi 14 of 36 to 0, Urdu 2 to 2, English 3 to 1); the Quran's own translations
(150 ayahs of 6+ words: Saheeh, Hindi, Jalandhry) found 150 of 150 before and after, and
nine item-4 probes (Roman Urdu and Hindi translations and English wordings) 5 before, 6
after (the Roman Urdu Basmala stays found). A column name of one word with no description
is read by the `deen` facet only when the word carries more information than an average
running word of its language (`gharib.informative`: "दुआ", "नमाज़" yes, "नाम", "देश" no).
An item that is only a surah's name is a
surah reference only with a reference context (fourth review): the word *surah* or
*sura* in any script ("Surah Yusuf", "Sura Maryam", "सूरह यासीन", "سورة يوسف"), an ayah
number or `n:m` ("Yusuf 12:4", "Maryam 19"), or the article that marks a surah's own name
("Al-Fatiha", "Alfatihah", "الفاتحة"); the loose spellings (vowels, doubled letters, a
joined article) are read only then. A bare "Ibrahim", "Yusuf", "Maryam", "Luqman", "Taha"
or "Yasin" is a person's name or a word, so one such item no longer makes a table about
the deen. Hindi names read the same way (fifth review): "सूरह यूसुफ", "सूरा मरयम",
"सूरह अल-बकरा", "सूरह यूसुफ 12:4" are surahs, spelled by transliterating Devanagari to
Latin letters (`quran.translit`, ISO 15919 style, no name list) and looking the consonant
skeleton up in the source's own surah index (101 of 114 skeletons name one surah; the 13
that name two are never read). A bare "यूसुफ", "मरयम" or "लुक़मान" stays a name, so a people
list is not a surah list. A Devanagari spelling of the Quran ("कुरान", "क़ुरान", "कुरआन")
is read as the Quran column word through the same transliteration
(`scripture_words.spelled`; a column name is split at spaces and punctuation, never inside a
word, `reads_as_scripture`). Not caught: a real list of bare surah names ("Fatiha", "Ikhlas") is researched
on the web like any names; write "Surah Ikhlas". An article name that is also a name
("Al-Hadid", a company) reads as the surah when it is the whole item.
- **Never training data:** what the helpers read (pages, found items, their reports) is
  outside text, so it is never a training candidate, even for a person with
  `training: on` (`stateless.no_training` around the helpers).

## Money

Every helper's model call goes through Iqtisad, and the run's cap is enforced there, at
admission, not by counting afterwards:

- The cap is bound as an Iqtisad envelope (`iqtisad.bind_cap`) for the whole run. Each
  call is admitted against what is left of it and holds its worst case until it is
  settled, under one lock, so helpers working at once cannot pass the cap together.
- A call the cap refuses costs nothing. Its row, and every row not yet started, is
  **skipped** with "The run reached its cost cap ($2.00) here", and the run ends
  `capped`.
- When your own spending limit is reached instead, the run stops the same way and the
  row says so.
- A failed or refused row costs nothing more. Each row's cost is counted on its own
  (`iqtisad.bind_part`) and learned as the cost of one row.
- A helper cut off by the queue's time limit or a restart is charged to the run before
  it ends: what it paid for, and the reservation of a call it still had running (its
  bound, as Iqtisad charges any cut-off call; the part counts it as `held` until the call
  settles). The resumed run's cap is what is left after that charge.
- **Retries spend from the same cap.** Retry prices the rows it tries again; when that is
  more than what is left of the run's cap, it is refused (409 `wide_retry_over_cap`) with
  the numbers ("Trying 2 rows again costs about $0.10, and $0.00 is left of this run's
  $0.10 cap: allow $0.10 more to try them."), and only a retry carrying that `extra_usd`
  raises the cap by it: the table asks you first, naming that figure.

## The table

The page and the card show the rows live (refreshed every 2 seconds while the run
works), each with its status: waiting, working, done, failed or skipped.

- **Cells:** each found value links to its page, with the page's sentence MIZAN kept
  beside it (a yes or no marked as the helper's reading, not checked); under the table,
  the run's count of values in their page's own words, the helper's readings and those
  not verified, with what each means; a
  value quoted from MIZAN's own Quran or hadith source shows its reference (and a
  hadith its grades, each with who graded it), Arabic text right to left in the Arabic
  face. Only an `http`/`https` link is ever made a link. An empty cell says why: not
  found, not verified, a ruling for a scholar, or not looked up on the web (the reason
  in full on hover and for screen readers). A table about the deen says so on the plan
  card before Start (`run.deen.message`).
- **Retry** tries the failed and skipped rows again; done rows stay. It is priced and
  refused like Start, and it spends from the run's own cap: beyond it, the card shows the
  extra cost and asks (a confirm naming the figure) before it allows that much more.
- **Stop** (with a confirm) starts no waiting row and cancels the working helpers. Rows
  not done are skipped, and Retry can try them later. A helper that had already
  answered keeps its row: the row is checked and written in a worker thread that
  finishes whatever Stop does, so no row is left working.
- **CSV export:** `wide-research-<run>.csv`, with each column's value, its link, its
  quote (for a value from MIZAN's own source, its link or reference twice) and a check:
  "in the page's own words", "the helper's reading of its page, not checked", "quoted
  from MIZAN's own Quran or hadith source" or "not verified". An empty
  cell is "not found", "not verified", "a ruling: ask a qualified scholar" or "not looked
  up on the web", never with a source. A cell or a header (a column's name) that would
  start a spreadsheet formula (`=`, `+`, `-`, `@`, a tab or a line break, also after
  leading spaces or in its full-width form such as `＝`) is written with a leading `'`.

When the run ends (done, stopped, capped or failed), you are told once ("Wide research
finished: 38 of 40 rows done; 2 failed (Retry tries them again). Of 112 values: 92 in
their page's own words; 9 the helper's reading of its page, not checked; 11 not
verified.") on your devices and linked channels. The notice opens the
run.

A run cut off by a restart or a time limit resumes: done rows stay, working rows wait
again, and what they spent before the cut is already the run's (see **Money**).

## Where it is kept

- **Store:** `private/<sha256(owner)>/wide.sqlite3` under `$MIZAN_DATA_DIR`, with
  `secure_delete`. Only your own file is ever opened, so another person's run id finds
  nothing.
- **Mahw:** deleting a chat erases the runs it started, with every row, and stops their
  working helpers (`wide.run.forget_chat`; the receipt counts "wide research runs").
- **Account deletion:** `wide.run.erase(owner)` removes the whole file and stops every
  helper still working for the person. After that the store makes no file again: a
  helper finishing late, the queue and the notice read and write only while the file is
  there, checked under the store's lock.
- **Logs:** a failed row is logged by its number only, with a fixed reason, the error's
  class, or the helper's status and error code. Its report, its error text and its
  values are never logged: they are a page's words and may hold an address or a phone
  number. The row itself shows the reason in fixed words. Known limit: Deep research,
  which Wide research's helpers share their machinery with, still logs the first 300
  characters of an angle that did not finish (`agents/research.py`, as before), so its
  log may hold a page's words; Wide research's own rows never go through that line.

## The API

Every route needs a signed-in person and acts on their own runs only; another person's
run answers 404 `wide_not_found`. Errors use the usual envelope with a `code`.

| Route | What it does |
|---|---|
| `POST /api/wide` | Plan a run: `{request, items?, csv?, columns?}` → `{run, rows, estimate, dropped, found_by}` (`found_by`: items, csv, words or search; `run.deen` the reading above, `run.scripture_columns` the columns read as scripture, `run.grades` the cells' Isnad counts). 422 `wide_no_items` (no search for a table about the deen), `wide_invalid` |
| `GET /api/wide` | Your runs, newest first (`limit` ≤ 100, `offset`) |
| `GET /api/wide/{id}` | One run and a page of its rows (`limit` ≤ 200, `offset`) |
| `PATCH /api/wide/{id}` | Change a proposed run's `items` or `columns`; the estimate is redone. 409 `wide_wrong_state` once started |
| `POST /api/wide/{id}/start` | Start it. 402 `wide_over_budget` (with `estimate`), 422 `wide_no_columns`, 409 `wide_wrong_state`, 409 `wide_deen` (about the deen, no text column), 409 `wide_busy` (as many runs working as you may) |
| `POST /api/wide/{id}/retry` | Try failed and skipped rows again, `{extra_usd?}`. 402 `wide_over_budget`, 409 when none, 409 `wide_retry_over_cap` (with `extra_usd` and `retry`: the cost beyond what is left of the cap; send that `extra_usd` to allow it), 409 `wide_busy` |
| `POST /api/wide/{id}/stop` | Stop a queued or running run |
| `GET /api/wide/{id}/export.csv` | The table as CSV |

Plan, Start and Retry count against `MIZAN_CHAT_PER_MINUTE`. When the spending ledger
cannot be read, nothing is priced or started (503 `wide_unavailable`).

**The tool:** `wide_research` (`{request, items, columns}`) is found through
`mizan_discover_tools` and never pinned into an ordinary chat. It only proposes a run in
your own store, bound to the chat, and starts nothing: you start the run yourself. It is
still not a read, since it writes to your store and leads to paid work: it asks per the
chat's permission mode (refused in plan mode), is held for you when no one is there, and
asks after Amanah found an instruction in what the run read, like any change the model
chooses. A helper (a `subtask` or `delegate_task` sub-agent) can never call it, and the
items it names count as yours only where your own words name them: text Amanah fenced
into a message (a page, a payload, a brief) is not yours, and inside a helper nothing is.
The answer's usage lists
the runs its `wide_research` calls proposed (`wide_runs`, each once, only ids the tool
itself returned) and is saved with the answer, so the chat can show each run's card
under it, also when the chat is opened again.

## Settings

| Setting | Group | Default | Range |
|---|---|---|---|
| `MIZAN_WIDE_MAX_ITEMS` | Chat limits | 100 | 1–100 |
| `MIZAN_WIDE_PARALLEL` | Chat limits | 4 | 1–8 |
| `MIZAN_WIDE_RUNS_PER_PERSON` | Chat limits | 1 (administrators: no limit) | 1–8 |
| `MIZAN_WIDE_RUN_USD` | Model | $2.00 | $0–100 |

## How it was checked

- `tests/test_wide.py`: items from words, tables and CSV with their origin, what counts
  as the person's own words, columns, the row schema and the source rule, the estimate
  and the refusal, the cap held at admission with helpers working at once, Stop, Retry,
  resume after a restart, Mahw and account erasure while helpers work (they stop, and no
  file is made again), another person's run (404), the CSV, the fenced
  brief, a run in hybrid mode with real read-only helpers, and the deen: ayah text from
  the source or nothing, a helper's altered ayah never kept, a ruling question that
  starts no helper and no search, a deen table in hybrid mode. After the first review:
  the tool asks like any change and is held after an Amanah finding, a helper never
  proposes a run and a fenced brief's items are never the person's, a cut-off helper
  charged at its bound so a resumed run keeps its cap, a retry spending from the run's
  own cap and asking for more, formula-escaped headers, one run at a time per person;
  the timed tests load Amanah's evidence model first (a fixture), since its cold load is
  not a helper's time.
- `frontend/src/features/wide/logic.spec.ts`: the table's reducer and the card's words;
  after the first review, each empty cell's words (not verified, a ruling, not looked up
  on the web), links only to web pages, Arabic text, hadith grades, the extra a retry
  beyond the cap needs, and the deen message before Start.
- `frontend/e2e/wide.spec.ts`: plan, edit the columns, Start, the live table, Retry, CSV
  export, the refusal over budget, found items and Stop, on desktop and phone, with axe.
