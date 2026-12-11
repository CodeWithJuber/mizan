# Phone: texts and calls through Twilio

MIZAN can text people and make short scripted calls for a person, through the
administrator's Twilio account, and a person can text MIZAN from their own phone. Every
text and call to someone else is asked first, every time, in every permission mode,
and is paid from the person's own spending limits ([Iqtisad](iqtisad.md)). The phone is
one of Bab's channels ([bab.md](bab.md)).

The code is in `backend/phone/`: `config.py` (the settings), `twilio.py` (the REST
client and the webhook signature), `numbers.py` (which numbers may be reached and
when), `store.py` (what is kept), `service.py` (linking, contacts, texts),
`inbound.py` (texts that come in), `calls.py` (scripted calls) and `gate.py` (the
approval card). The tools are in `backend/skills/builtin/phone.py`; the page is
Settings → Phone (`frontend/src/pages/PhonePage.tsx`, `features/phone/`).

## What a person can do

- **Set their name** (Settings → Phone → Your name). Every text ends
  "- <name>, sent with MIZAN. Reply STOP to opt out." and every call says it is
  for that person. Texts and calls wait until the name is saved: it is never
  guessed from an account name (D-0204).
- **Link their phone** with a 6-digit code MIZAN texts to it (one text, charged).
  The code works for 10 minutes; five wrong tries end it; a new one may be asked
  for after a minute. At most 3 codes an hour and 5 a day go to one number, from all
  accounts together, and one person asks for at most 3 an hour and 5 a day, so MIZAN
  cannot be used to flood a stranger with codes (`too_many_codes`, 429; a refused
  request is charged nothing and sends nothing; D-0209). Only a keyed hash of the
  code (HMAC-SHA256) is kept, and of the number only its keyed hash and the time
  for that count. **Unlink** stops it at once.
- **Text MIZAN** from the linked phone: the text is a turn of their own MIZAN chat
  and the answer comes back as a text they pay for (see Texts that come in).
- **Keep contacts**: names they may say in a chat ("text Mum I am on my way").
- **Ask in a chat** for a text (`send_sms`) or a call (`place_call`). Both tools are
  found through `mizan_discover_tools`, never pinned into every request.
- **See every text and call** with its status and cost, and each call's spoken
  answers written down (Settings → Phone → Texts, Calls). A link code's text is
  listed without the code.

## Rules every text and call keeps

- **Asked first, always.** `send_sms` and `place_call` are in
  `approvals.ALWAYS_ASK`: asked in every mode, after an "Always" too, held when the
  run is unattended (a watcher, a schedule, a text that came in), refused when
  there is no one to ask. The card names the number (and the contact), every word
  as it will be sent or said, and the price (a call: its longest length and most
  cost). A held text or call is checked again in full when it is allowed, hours
  later if need be, and the card is sealed: the SHA-256 of what it showed (the
  number a contact name gave, every word with the signature name, the price) is
  kept with the held action, and if what would be sent when it is allowed differs
  in any of them, nothing is sent and MIZAN asks again with a new card
  (`changed_since_shown`; D-0208). A seal the model writes into the arguments is
  replaced by the card's own. An "always" sent for a text or a call anyway (by a
  client that offered it) is an Allow of that one call, and nothing is kept. In the
  chat the card shows these as rows: **To**,
  **The text, as it is sent** (every word, line breaks kept) and **Cost** (parts
  and price); for a call **It says first** (the disclosure), **Then it says**,
  **It asks** (numbered) and **Length and cost** (`preview` on the
  `approval_request` event, `features/phone/logic.ts` `cardRows`). It offers no
  **Always in this chat** (`always_asks`), since a text or a call is asked every
  time.
- **Never a number from outside text.** The recipient is a number the person typed
  in the chat or a contact they named there; a number read on a page, in an email,
  a document, a tool result or a text that came in never chooses who MIZAN texts or
  calls (`gate.py`, D-0204). What counts as the person's own words is their chat
  messages and answers with outside text taken out: Amanah's fences around a text
  that came in or a webhook's values, ```` ``` ```` and `---` blocks and `>` lines at any
  length, a labelled block ("Page:", "E-mail:", "Message:", "Document:", "Text:" and
  the other labels Amanah reads) at any length, to the end of its line or, for a
  label alone on its line ("Message:" with the text below it), up to the next blank
  line, and a quote of 30 characters or more. What the person writes on the line
  after a labelled line, or after the blank line that ends a block, is theirs. What
  cannot be told from the person's own words counts as theirs: a plain paste with no
  quote marks, a quote shorter than 30 characters, and a line such as "Phone: +92 …"
  (an email signature). For those the card is the guard: it shows the number before
  anything is sent.
- **Never emergency, premium-rate or shared-cost numbers**, MIZAN's own number, or a
  phone that replied STOP (`numbers.allowed`, `phonenumbers` metadata).
- **Calls only from 08:00 to 21:00 where the phone is**, in every time zone the
  number may ring in; a number whose zone is unknown is never called. A call asked
  for outside those hours is refused, not held, so a held call allowed at night
  never rings (D-0206).
- **A daily limit per person**: `MIZAN_PHONE_DAILY_LIMIT` texts and calls across the
  last 24 hours, link codes and MIZAN's replies to texts from the person's phone
  counted, for administrators too. The count is kept apart from the texts (a time and
  a kind each: no words, no number), so erasing a chat with Mahw does not lower it
  (D-0209).
- **Paid before it is sent**: the price is admitted by Iqtisad first
  (`budget_exhausted` when the limits leave no room) and refunded when Twilio
  surely did not send it.
- **Quran never in a call.** A call whose words hold Quranic text (Quranic words, a run of four or more Arabic
  words, or a Quran or hadith reference) is refused: Quran is never synthesised into
  a voice.

## Texts

The text sent is exactly the person's words plus the signature, at most 480
characters of their own. The card gives its parts (GSM-7 160/153, UCS-2 70/67) and
cost: parts × `MIZAN_PHONE_SMS_USD`. Twilio's answer (sid, status) is kept; a text
Twilio refused for the number (`invalid_number`, `opted_out`) is not charged.

## Calls

A call is TwiML MIZAN serves for that call alone (D-0206):

1. **It says it is an AI first:** "Hello. This is an AI assistant calling on behalf of
   <name>, using MIZAN. This call is not recorded; your spoken answers are written
   down for <name>."
2. It says the person's script (at most 600 characters), in an English voice
   (`en-US`, `en-GB`, `en-IN` or `en-AU`).
3. It asks up to 3 questions (each at most 200 characters), each with
   `<Gather input="speech">`; what Twilio's speech recognition heard is kept as the
   answer with its confidence, once per question.
4. It thanks the callee and hangs up.

**Nothing is recorded** (no `<Record>`, D-0203). The longest call
(`MIZAN_PHONE_CALL_MAX_MINUTES`, 5) is admitted before dialing and Twilio ends the
call there (`TimeLimit`); when Twilio reports the call ended, the charge is settled
once to the minutes it lasted (started minutes × `MIZAN_PHONE_CALL_MINUTE_USD`,
never above what was admitted). A call that never answers costs nothing. Each call not yet settled is
also kept in `phone.db` (`owed`: its reference, owner, fee row, most cost, Twilio's
call SID and when its longest length ends; no number, no words). When Twilio's
report has not come 10 minutes after the call's longest length (ring time
included), MIZAN asks Twilio how it went (`GET …/Calls/{sid}.json`, its `status` and
`duration`) and settles it the same way; a call Twilio cannot tell about yet is
asked again every 30 minutes. A call whose chat Mahw erased while it rang hangs up
at Twilio's next fetch of its words and is settled from its report all the same, so
no call stays charged at its most. This also runs after new calls are turned off
(no `MIZAN_PHONE_NUMBER` or `MIZAN_PUBLIC_URL`), when Twilio's reports no longer
reach MIZAN (`Config.settles`); with `MIZAN_PHONE` off or no
`MIZAN_PHONE_CALL_MINUTE_USD`, the calls not yet settled wait, charged at their most,
until both are back, and are then settled. One known limit: when Twilio never
answered the request to place a call (a timeout, so no call SID), MIZAN cannot ask
about it. If Twilio did place it, its report still settles it by reference; only a
request that never became a call stays charged, at most the longest call's price
(`MIZAN_PHONE_CALL_MAX_MINUTES` × `MIZAN_PHONE_CALL_MINUTE_USD`). Calls need
`MIZAN_PUBLIC_URL` on https: Twilio fetches the call's words from it.

## Texts that come in

Twilio posts each text to `POST /api/public/twilio/sms`. MIZAN reads it only when it
is signed (`X-Twilio-Signature`, HMAC-SHA1 of `MIZAN_PUBLIC_URL` + the path and the
sorted form fields with the auth token) and its `AccountSid` is the configured one.

- STOP (and Twilio's other opt-out words) is kept for that phone: MIZAN never texts
  or calls it again until it texts START. HELP is answered by Twilio itself.
- Only a linked phone reaches MIZAN; any other gets no answer and costs nothing.
- **A text is data, not a command.** Who sent a text cannot be proven (a sender
  number can be forged), so its words reach the chat fenced as data under the
  person's own note saying so, no MIZAN recipe or replay runs on it, and nothing is
  learned or kept from its turn (`learning: off` for it; never training data). In
  orchestration `mizan` the model answers in words with no tool at all. Otherwise
  the turn denies by default (D-0208): a tool runs on a text alone only if it is on
  a short list of local reads that neither carry data out nor change anything
  (`approvals.UNPROVEN_READS`: `mizan_discover_tools`, `recall_memory`,
  `query_knowledge`, `read_result`, `calendar_read`, `disambiguate_sense`).
  Everything else is held for the person in the app with its exact parameters, as
  an unattended run holds an action, and runs only if they allow it there: every web
  read or search, `http_get`/`http_post`, the browser, every connector tool, files
  and projects, memory, decisions (`record_decision` keeps nothing), skills,
  watchers, schedules, sub-agents and every send. An "Always" given in the app, a
  read-only hint or a project's allow rule does not cover a text. What MIZAN checks
  about the answer reaches nothing outside either (D-0210): Sidq opens no link the
  answer holds (checking a link requests it, query string and all, so a forged text
  could have a link carry the person's notes out; since D-0262 it opens none in any
  run, so a turn started by a text needs no rule of its own), and Ahl al-Dhikr asks only the
  person's own `ilm`, never Wikipedia or a web search, as for a question about the
  deen. Later, a text's words are never recalled in the person's other chats as
  something they said (`Dhikr.recall_conversations` leaves out messages that came
  by an unproven channel, as it leaves out `stateless` ones, D-0211); the phone's
  own chat still holds them, fenced. Known limit: a later turn the person sends in
  the app *inside that same chat* has those fenced texts in its own history, as any
  chat has its earlier messages (its hand-off and Qasd's prior read them too); they
  stay fenced data and never leave that chat.
- **Past the daily limit, no turn.** Each text that starts a turn counts toward the
  daily limit at once (its reply), and the longest reply (4 parts) must fit the
  person's spending limits first (Iqtisad, administrators too). Past either, the text
  is not read or answered and no model is asked; one notice a day says so in the
  phone's chat in the app. A flood of texts, forged or not, cannot run up cost.
- The answer is sent back as a text (at most 4 parts), charged to the person, only
  to the linked phone: never to a number or address a text names. It carries no
  link: every link (any scheme, `www.`, a host name, an e-mail address, a markdown
  link's address) is replaced by "(open MIZAN to see the link)" in the answer's
  language (`inbound.reply_text`, D-0212), so the person is never texted a link a
  forged text asked for. The answer is read for links in its first 8,192
  characters (`inbound.SCAN_LIMIT`); what lies past that is neither read nor
  texted, the reply ends with "... (the rest is in your MIZAN chat)" and the chat
  keeps the whole answer. Within that, a scan from left to right finds them, each
  character read a bounded number of times (`inbound._Links`, D-0250), so a long
  run such as `a.a.a.…` cannot hold the server: the pattern it replaced took 6.7 s
  for 16,000 characters of `a.`, and the scan takes 0.03 s. Links are found in the
  answer as a phone reads it, one character for one (`inbound._as_read`):
  full-width letters, colons and slashes as
  their plain ones, and an ideographic, full-width or half-width full stop (`。`,
  `．`, `｡`) as a dot where it joins the labels of a host (`inbound._host_dot`,
  D-0249). That is after a label, and either before the host's last label when that
  is a top-level name, or before labels that a path, query, fragment or port ends.
  - A top-level name is one of IANA's 151 internationalised ones, as its a-label or
    u-label in any case (`phone/tlds.py`, from IANA's list version 2026121100, read
    on 11 Dec 2026): `中国`, `台灣`, `한국`, `рф`, `भारत` and so on. `日本` is not one.
  - Or it is ASCII letters shaped like a top-level name: 2 to 18 of them, the bounds
    of that list. After a Latin label any case counts (`EVIL。COM`). After a word in
    another script only lower case counts, because there a capital starts an English
    sentence (`好的。OK`).
  - A label's vowel signs are part of it (`उदाहरण.भारत`, `ตัวอย่าง。ไทย`).
  - With an ordinary dot the same list decides where no address follows: a host's
    last label is a top-level name when it is punycode (`xn--…`), or letters followed
    by a port, path, query or fragment, or a name on IANA's list, or ASCII letters
    of that shape (D-0251). So Hindi `है.आप` and `例子.未知` (two words joined by a
    dot, neither a top-level name) stay, while `है.आप/x`, `例子.未知:8080`,
    `उदाहरण.भारत` and `a.abcdefghijklmnopqr` go.
  - Letters of another script right after the last name belong to the words that
    follow, not to the host (Chinese and Japanese have no spaces): in
    `请访问evil.com查看`, `evil.comを参照`, `evil.comالان`, `evil.io好` and
    `example.co.uk是` the link goes up to the end of the name and the rest stays
    (D-0252). The name is the ASCII letters before that letter (2 to 18, the shape
    of a name; the 1,284 ASCII names are not kept), or else the longest name on the
    list. A combining mark, a variation selector or a zero-width joiner or non-joiner
    right after the name counts like a letter. A format or other default-ignorable
    character anywhere in a host (U+00AD, U+200B, U+200D, U+2060, U+FEFF, U+180E, U+034F,
    a tag character: before, inside or after a label or its dot, in the name too) is read
    as a letter, so `evil\u00ad.com` loses its link, the invisible character with it,
    as a phone that drops it would link `evil.com` (D-0253). A wide full stop gets the ASCII case only, since `。中国是…` is a sentence.

  So `evil。example/pay`, `EVIL。COM`, `例子。中国`, `例子。中国。` and
  `例子。テスト:8080/x` go. A sentence's end is left: `今天下雨。明天晴。`,
  `好的。OK`, `我爱日本。日本。`, or one just before a link, of which only the link
  goes. The words kept stay as written.

  What it cannot catch:
  - A top-level name added to the root zone after that version. A host ending in one
    after a wide full stop, with no path, keeps its link until `phone/tlds.py` is
    refreshed from a newer IANA file.
  - A host with no path whose last label is an upper-case Latin name after a label in
    another script (`例子。COM`).

  What it takes too:
  - A Chinese or Japanese sentence followed with no space by a lower-case Latin word
    (`好的。ok`), and two Latin words joined by a wide stop (`Done。Next`).
  - A sentence that is only a top-level name (`…。中国。`). It reads like a host at
    a sentence's end (`例子。中国。`), which must go.
  - A word joined to the next by a dot with no space where the second is a real
    top-level name (`main.py`), or a path, port, query or fragment follows it.

  The chat keeps the answer as written.

## What is kept, and forgetting

Per person in `private/<sha256(owner)>/phone.sqlite3` (`secure_delete`): contacts,
texts sent (a link code's text without the code), calls placed and each call's
answers, and the daily count (a time and a kind each). Every number is sealed with
the connectors key. A shared `phone.db` keeps the links, waiting codes (keyed hashes
only), when codes went to each number (its keyed hash), opted-out phones, each call's
reference for Twilio's callbacks and what each unsettled call owes (no number, no
words). Nothing logs a number, a code or a message.

- **Mahw**: deleting a chat erases the texts and calls it asked for, with each
  call's answers, and searches for traces (`phone texts`, `phone calls`,
  `call answers`). The daily count stays, and a call still ringing keeps only what
  it owes until it is settled.
- **Account deletion** erases the person's file, link (in `phone.db` and Bab's
  `bab.db` "sms" row, so a text from that phone maps to no one), codes, call
  references and what their calls owe (`phone.store.erase`).
- **Receipts**: each link, text, call and call end is a Sakk receipt with digests of
  the number and the words and the price, never the content.

## Turning it on (administrator)

Settings → Developer → System settings → Phone ([admin-settings.md](admin-settings.md)):

1. Make a Twilio account and buy a number that can send SMS and make calls.
2. Set `MIZAN_PHONE` to `on`, `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` (sealed, never
   shown again), `MIZAN_PHONE_NUMBER` (with its country code), and optionally
   `MIZAN_PHONE_MESSAGING_SERVICE_SID` to send texts through a Messaging Service.
3. Set the prices you pay: `MIZAN_PHONE_SMS_USD` per text part and
   `MIZAN_PHONE_CALL_MINUTE_USD` per call minute. Empty turns texts or calls off.
4. Make sure `MIZAN_PUBLIC_URL` is this server's `https://` address: Twilio signs
   every webhook for it, and calls and inbound texts stay off without it. In the
   Twilio Console, point the number's messaging webhook ("A message comes in", HTTP
   POST) at `<MIZAN_PUBLIC_URL>/api/public/twilio/sms`. Calls need no setting there:
   each call names its own addresses.
5. Check the sender rules of the countries you text: in the US, texts from a 10-digit
   long code must be registered for A2P 10DLC (a brand and a campaign) or carriers
   block them; toll-free numbers need toll-free verification; many countries require
   a registered alphanumeric sender or forbid one. Twilio's console lists each
   country's rules.

`GET /api/phone` tells a person whether texts and calls are set up; the page says what
is missing. The account SID must be Twilio's shape (`AC` and 32 hexadecimal
characters, either case; a call's SID is `CA` and 32): MIZAN puts nothing else into
a Twilio address (`bad_account`). It reads at most 64 KB of any Twilio answer.

## API

| Route | Who | Purpose |
|-------|-----|---------|
| `GET /api/phone` | each person | set up or not, prices, daily limit, your linked phone, today's count, your name |
| `PATCH /api/phone` | each person | the name your texts and calls carry |
| `GET`/`POST /api/phone/contacts`, `DELETE /api/phone/contacts/{id}` | each person | your contacts (paginated) |
| `GET /api/phone/texts` | each person | texts sent for you, newest first, with costs (paginated) |
| `GET /api/phone/calls`, `GET /api/phone/calls/{id}` | each person | calls placed for you; one with its answers (another's: 404) |
| `POST /api/phone/link`, `POST /api/phone/link/confirm`, `DELETE /api/phone/link` | each person | text a code, link with it, unlink |
| `POST /api/public/twilio/sms` | Twilio (signed) | texts that come in |
| `POST /api/public/twilio/voice/{ref}`, `…/answer/{step}`, `…/status` | Twilio (signed) | a call's words, each spoken answer, how it ended |

Errors carry a typed code (`phone_off`, `calls_off`, `name_missing`,
`recipient_missing`, `no_such_contact`, `invalid_number`, `emergency`,
`premium_rate`, `shared_cost`, `own_number`, `opted_out`, `quiet_hours`, `scripture`,
`daily_limit`, `budget_exhausted`, `wrong_code`, `code_expired`, `too_many_tries`,
`too_soon`, `too_many_codes`, `changed_since_shown`, `bad_account`, …).

## Next

- **Live voice** with Twilio ConversationRelay: the callee talks with MIZAN in real
  time over a WebSocket (speech to text and text to speech by Twilio), each turn
  through the same gates; it needs a per-turn model budget and an interruption
  policy before it is built.
- Other call languages, with a voice the administrator chooses per language.
- Posting a call's answers into the chat that asked for it when the call ends.
- Recording, only when both sides are told at the start and the callee stays on,
  kept per person and erased by Mahw (D-0203).
