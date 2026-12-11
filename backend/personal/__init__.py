"""Your own context (docs/my-knowledge.md): what a person gives MIZAN once so it is
used in their chats and with their agents.

- ``knowledge``: files (PDF, text, Markdown, CSV, Word) a person uploads for every
  chat (``me``), for one of their agents (``agent:<id>``) or one of their projects
  (``project:<id>``), read once, cut into passages and found again by BM25; the
  passages reach the model fenced by Amanah as data and are cited under the answer.
- ``instructions``: "What should MIZAN know about you?" and "How should MIZAN
  answer?", placed in the system prompt after MIZAN's rules and before an agent's
  persona; refused when they try to override the rules.
- ``prompts``: named prompts with ``{{variables}}``, reused by typing ``/name``.

Everything lives in the person's own ``private/<sha256(owner)>/personal.sqlite3``
(``store``), with the originals of their files beside it in ``knowledge/``.
"""
