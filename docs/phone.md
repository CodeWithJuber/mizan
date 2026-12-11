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
  guessed from an account name (D-0089).
- **Link their phone** with a 6-digit code MIZAN texts to it (one text, charged).
  The code works for 10 minutes; five wrong tries end it; a new one may be asked
  for after a minute. Only a keyed hash of it (HMAC-SHA256) is kept. **Unlink** stops it at once.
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
  later if need be.
- **Never a number from outside text.** The recipient is a number the person typed
  in the chat or a contact they named there; a number read on a page, in an email,
  a document, a tool result or a text that came in never chooses who MIZAN texts or
  calls (`gate.py`, D-0089).
- **Never emergency, premium-rate or shared-cost numbers**, MIZAN's own number, or a
  phone that replied STOP (`numbers.allowed`, `phonenumbers` metadata).
- **Calls only from 08:00 to 21:00 where the phone is**, in every time zone the
  number may ring in; a number whose zone is unknown is never called. A call asked
  for outside those hours is refused, not held, so a held call allowed at night
  never rings (D-0091).
- **A daily limit per person**: `MIZAN_PHONE_DAILY_LIMIT` texts and calls across the
  last 24 hours, link codes counted, MIZAN's replies to the person's own phone not.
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

A call is TwiML MIZAN serves for that call alone (D-0091):

1. **It says it is an AI first:** "Hello. This is an AI assistant calling on behalf of
   <name>, using MIZAN. This call is not recorded; your spoken answers are written
   down for <name>."
2. It says the person's script (at most 600 characters), in an English voice
   (`en-US`, `en-GB`, `en-IN` or `en-AU`).
3. It asks up to 3 questions (each at most 200 characters), each with
   `<Gather input="speech">`; what Twilio's speech recognition heard is kept as the
   answer with its confidence, once per question.
4. It thanks the callee and hangs up.

**Nothing is recorded** (no `<Record>`, D-0088). The longest call
(`MIZAN_PHONE_CALL_MAX_MINUTES`, 5) is admitted before dialing and Twilio ends the
call there (`TimeLimit`); when Twilio reports the call ended, the charge is settled
once to the minutes it lasted (started minutes × `MIZAN_PHONE_CALL_MINUTE_USD`,
never above what was admitted). A call that never answers costs nothing; one whose
end Twilio never reports stays charged at its admitted most. Calls need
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
  person's own note saying so, no MIZAN recipe or replay runs on it, and every
  change it leads to is held for the person in the app, where an "Always" does not
  cover it (D-0090). Its words are never training data.
- The answer is sent back as a text (at most 4 parts), charged to the person.

## What is kept, and forgetting

Per person in `private/<sha256(owner)>/phone.sqlite3` (`secure_delete`): contacts,
texts sent (a link code's text without the code), calls placed and each call's
answers. Every number is sealed with the connectors key. A shared `phone.db` keeps
the links, waiting codes (keyed hashes only), opted-out phones and each call's reference
for Twilio's callbacks. Nothing logs a number, a code or a message.

- **Mahw**: deleting a chat erases the texts and calls it asked for, with each
  call's answers, and searches for traces (`phone texts`, `phone calls`,
  `call answers`).
- **Account deletion** erases the person's file, link, codes and call references
  (`phone.store.erase`).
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
is missing.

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
`too_soon`, …).

## Next

- **Live voice** with Twilio ConversationRelay: the callee talks with MIZAN in real
  time over a WebSocket (speech to text and text to speech by Twilio), each turn
  through the same gates; it needs a per-turn model budget and an interruption
  policy before it is built.
- Other call languages, with a voice the administrator chooses per language.
- Posting a call's answers into the chat that asked for it when the call ends.
- Recording, only when both sides are told at the start and the callee stays on,
  kept per person and erased by Mahw (D-0088).
