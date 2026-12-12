
## Review fixes (PR P), finding 7b — please confirm from Twilio's docs

1. Fetching one call: `GET https://api.twilio.com/2010-04-01/Accounts/{AccountSid}/Calls/{CallSid}.json`
   (Basic auth with the account SID and auth token). Does the JSON answer carry
   `status` (one of queued, ringing, in-progress, completed, busy, failed, no-answer,
   canceled) and `duration` (the call's length in seconds, as a string, set once the
   call has ended)? `backend/phone/twilio.py` `Client.call_status` reads exactly these
   two fields; `backend/phone/calls.py` `sweep` asks it 10 minutes after a call's
   longest length when no status callback came.
2. Is a Call SID always `CA` followed by 32 lowercase hexadecimal characters, and an
   Account SID always `AC` followed by 32 lowercase hexadecimal characters
   (`twilio.CALL_SID`, `twilio.ACCOUNT_SID`)? An uppercase SID would now be refused
   as `bad_account`.
