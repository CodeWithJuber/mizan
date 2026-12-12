# PR P: Phone calls and SMS (Twilio)

Worktree `/home/user/wt/mizan-phone`, branch `ccr-7b6d230e-z77qst-phone`, ports 8784/4194.
Read `r22-common.md` first; its rules bind you. The Twilio developer-kit skills are available to you
(`twilio-developer-kit:*`, e.g. `twilio-sms-send-message`, `twilio-voice-twiml`,
`twilio-voice-conversation-relay`, `twilio-security-api-auth`, `twilio-messaging-webhooks`,
`twilio-compliance-traffic`): load the ones you need, and still verify the API live (Context7 or
Twilio's docs) before writing code. No real Twilio account or key exists here: use test credentials
shapes built at run time and mocked HTTP (`httpx.MockTransport`, as the Bab tests do).

## What a person gets
"Text Ahmed that I'm 10 minutes late", "call the clinic and ask if they're open on Saturday": MIZAN
shows exactly what it will send or say, to which number, and what it costs, and does it only when the
person presses Send or Call. Texts sent to the person's own MIZAN number come in like a chat.

## Order (commit each step working)
1. **Setup (admin).** Runtime settings: `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN` (sealed, never
   shown again), the MIZAN phone number or Messaging Service SID, a per-message and per-minute price
   for Iqtisad (`MIZAN_PHONE_SMS_USD`, `MIZAN_PHONE_CALL_MINUTE_USD`), and `MIZAN_PHONE` on/off.
   Pick live between the official `twilio` Python library and plain `httpx` against the REST API
   (MIZAN already has httpx); record why.
2. **Link your number.** A person links their own phone by a code sent to it (Bab's link pattern,
   `gateway/store.py`: 128-bit or 6-digit with attempt limits; stored hashed; 10 minutes). Numbers
   are normalised with `phonenumbers` (already used by Bab WhatsApp) and stored sealed.
3. **Send a text.** A tool `send_sms` (found through `mizan_discover_tools`): the recipient is a
   number the person typed or named from their own contacts in this chat (never one read from a page
   or a document), the text is shown in full, the cost shown; **always asked first, in every mode**
   (add it to the always-ask set), held when unattended, never sent by a watcher on its own. Charged
   with `iqtisad.charge_fee`. A Sakk receipt (number digest, text digest, cost). STOP/HELP replies are
   honoured (keep an opt-out list; Twilio's Messaging Service handles the carrier side).
4. **Inbound SMS as a Bab channel.** `POST /api/public/twilio/sms` with the `X-Twilio-Signature`
   checked (HMAC-SHA1 over the full URL and the sorted params; constant time; reject on mismatch);
   only from a linked number; each message is a turn of the person's chat through `_bab_turn` like
   Telegram, fenced as outside data where forwarded; replies by SMS, charged.
5. **A scripted call.** A tool `place_call`: MIZAN writes the script and the questions, the person
   approves them (asked first, every mode), Twilio calls with TwiML: the first words always say it is
   an AI assistant calling on behalf of the named person; `<Say>` the script; `<Gather input="speech">`
   for answers; no recording unless both sides are told at the start and the callee stays on (record
   that choice); the transcript (from Gather's speech results) is kept per person and erased by Mahw.
   Call status webhook `POST /api/public/twilio/voice/...` signature-checked. Charged per minute after
   the call from Twilio's reported duration, admitted for a maximum length first
   (`MIZAN_PHONE_CALL_MAX_MINUTES`, default 5).
6. **Next (do not build now, describe in the report):** a live two-way voice conversation through
   ConversationRelay.

## Rules specific to phones
Calls only between 08:00 and 21:00 in the callee's time zone (from the number's region); no calls to
emergency numbers or premium-rate ranges (`phonenumbers` number type); at most N calls/texts per
person per day (setting); never call or text a number found in outside text; Quran recitation is
never synthesised in a call.

## Tests (first)
Signature check (good, bad, missing, URL variants); unlinked sender ignored; send asks in Full auto
too; unattended holds; cost charged once and refused when money is gone; STOP honoured; quiet hours;
premium/emergency refused; transcript erased by Mahw; the auth token never in logs or responses;
another person's number/transcript is 404. Frontend: Settings → Phone (link, unlink, history of sent
texts and calls with cost), the approval card shows number, text and cost (Playwright desktop, phone,
axe).

## Owner's steps (report + docs)
A Twilio account, a number, the auth token saved in the environment's secure form; US A2P 10DLC
registration for texts to US numbers; any country's sender rules.

## Docs
`docs/phone.md` (new), `docs/bab.md`, `docs/iqtisad.md`, `docs/admin-settings.md`, CHANGELOG,
CLAUDE.md, API reference.
