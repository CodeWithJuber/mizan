"""The Inbox's typed errors: a stable code, an HTTP status and a sentence that says
what to do. Never a server's own words, a password or a line of mail."""

from __future__ import annotations

# One row per code (code, status, sentence), so a code never has a status without
# its sentence or the other way round.
_ERRORS: tuple[tuple[str, int, str], ...] = (
    ("invalid_host", 422, "That server name is not valid: use a name such as imap.example.com"),
    ("tls_required", 422, "Only encrypted ports are used: IMAP on 993, SMTP on 465 or 587"),
    ("host_refused", 422, "That server resolves to an address MIZAN may not reach (a private "
     "or local network); use the provider's public server name"),
    ("auth_failed", 422, "The server refused the user name or the password. Use an app "
     "password, or the provider's connector"),
    ("tls_failed", 502, "A secure connection could not be made: the server's certificate did "
     "not match its name, or it offered no TLS"),
    ("timeout", 504, "The mail server did not answer in time; try again later"),
    ("unreachable", 502, "The mail server could not be reached; check its name and port"),
    ("too_large", 502, "The server sent more than MIZAN reads at once; that message was skipped"),
    ("server_error", 502, "The mail server answered with an error; try again later"),
    ("send_uncertain", 502, "The connection ended after the message was handed over: check "
     "your Sent folder before sending it again"),
    ("mailbox_changed", 409, "The mailbox changed on the server; refresh it and open the "
     "message again"),
    ("already_sent", 409, "This draft was already sent"),
    ("send_in_progress", 409, "This draft is being sent now"),
    ("maybe_sent", 409, "This draft may have been sent already: check your Sent folder, then "
     "send it again only if it is not there"),
    ("confirm_mismatch", 409, "Confirm the recipient this draft goes to before sending it"),
    ("refresh_running", 409, "This account is being refreshed now"),
    ("erase_incomplete", 503, "The account's reminders could not be removed, so nothing was "
     "removed; try again"),
    ("too_many_accounts", 409, "At most 3 mail accounts: remove one first"),
    ("account_exists", 409, "That address is already added"),
    ("no_agent", 409, "No agent can write for you now: choose a default agent first"),
    ("click_required", 403, "Mail is sent only from the Inbox, by your own click"),
    ("not_found", 404, "No such item of yours"),
    ("invalid_request", 422, "The request is not valid"),
    ("budget_exhausted", 402, "Your spending limit is reached; nothing was sent to the model"),
    ("model_unavailable", 503, "The language model is unavailable now; try again later"),
    ("store_unavailable", 503, "The Inbox store could not be opened; nothing was changed. Try "
     "again once MIZAN's data directory is writable"),
    # The connectors' code for the same failure (connectors/secrets.py).
    ("secrets_unreadable", 503, "The saved password cannot be decrypted (the server's key "
     "changed): remove the account and add it again"),
)  # fmt: skip

STATUS = {code: status for code, status, _sentence in _ERRORS}
MESSAGES = {code: sentence for code, _status, sentence in _ERRORS}


class InboxError(Exception):
    def __init__(self, code: str, message: str = ""):
        self.code = code if code in STATUS else "server_error"
        self.message = message or MESSAGES[self.code]
        super().__init__(self.code)

    @property
    def status(self) -> int:
        return STATUS[self.code]

    def detail(self) -> dict:
        return {"code": self.code, "message": self.message}
