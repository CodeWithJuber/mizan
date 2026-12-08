"""Inbox: each person's own mail, read by MIZAN and answered only by their click.

- ``net``: connections to the person's mail servers: TLS always, to an address
  vetted once (no DNS rebinding), every read bounded, one deadline per operation.
- ``mail``: read-only IMAP (EXAMINE, UID SEARCH, UID FETCH with BODY.PEEK) and SMTP
  submission.
- ``accounts``: the person's store, ``private/<sha256(owner)>/inbox.sqlite3``.
- ``triage``: MIZAN's own classifier (Tamyiz) for act / reply / read later / ignore.
- ``assist``: the summary and the draft reply (one Lisan call each, mail fenced as data).
- ``service``: what the routes in ``api/main.py`` do.

See ``docs/inbox.md``.
"""
