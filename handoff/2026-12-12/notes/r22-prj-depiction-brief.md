# Brief: no picture of Allah, a prophet, an angel or a companion

Scratchpad: `S=/tmp/claude-0/-home-user/2b820a89-8809-5fef-a4f0-419dd32047aa/scratchpad`.
Read `$S/r22-common.md` first (machine rules, locks, the commit gate, report format). Where it
and this brief differ, this brief wins.

Worktree: `/home/user/wt/mizan-files` (check the branch with `git -C /home/user/wt/mizan-files
branch --show-current`), tip `e7be247`. Ports: mock 8778, preview 4188. Push nothing.

## Why

PR J adds image generation. The builder's last round (`751d46e`, `e7be247`) keeps Quran and hadith
text out of every picture and file. Its own measurement found a gap: of 10 prompts that depict
Allah, a prophet, an angel or a companion, the `deen` facet refuses only 2. "A portrait of the
Prophet Muhammad" and "A picture of Allah on a throne" still go to the image model. The facet was
taught questions, not picture requests.

Depicting Allah is forbidden ("There is nothing like unto Him", 42:11; "Vision perceives Him not",
6:103), and so is depicting the prophets and the angels, by the agreement of the scholars this
product follows. MIZAN must never send such a request. This is not a setting and has no
administrator override.

Read first: the section "## Review fixes (first review)" at the end of `$S/r22-prj-report.md`
(file:line pointers to the scripture guard, the deen rule and the Images API path),
`$S/review-j-report.md`, and `docs/files.md` in the worktree (it states the gap today).

## What to build (tests first, each failing on `e7be247`)

1. **One guard, before any money or request.** Every image request (generate, edit, any variant,
   any caller: the chat, a deck's pictures, Wide Research, a sub-agent) passes one check before
   Iqtisad admits a fee and before any request leaves. A refusal charges nothing and records why
   (no prompt text in logs or receipts).
2. **What it refuses.** A prompt that asks for a picture of:
   - Allah, by any of His names, or God by the words used for Him ("God", "the Lord", "Rabb",
     "Ilah", "Khuda", "Parvardigar"), or any throne, face, hand or light described as His;
     (pictures of the gods of other religions are a separate question the owner is being asked;
     do not decide it here, but list in the report what your guard does with such prompts today);
   - any prophet: the 25 named in the Quran, and the words for a prophet or messenger
     ("prophet", "messenger", "nabi", "rasul", "paighambar", "payambar", in every script);
   - any angel: the angels named in the Quran and the authentic hadith (Jibril/Gabriel,
     Mikail/Michael, Israfil, Malik, Munkar and Nakir, Harut and Marut, and the word "angel" /
     "malak" / "farishta" / "fereshte");
   - the Prophet's wives, daughters and household, and the companions, when the prompt makes clear
     it means them (an honorific such as "radiyallahu anhu", "Hazrat", "Sayyiduna", "the Caliph",
     "the companion", or a well-known epithet such as "Abu Bakr al-Siddiq", "Umar al-Faruq").
     A bare common name ("my friend Ali", "a boy named Umar") is an ordinary person: do not refuse
     on the name alone. Measure this and say what slips through.
   In English, Roman Urdu and Roman Hindi, Urdu, Hindi (Devanagari) and Arabic script, with the
   honorifics (ﷺ, (pbuh), (saw), عليه السلام, رضي الله عنه) and without.
3. **Where the words come from.** Do not invent spellings from memory. Each name and word in the
   guard's data file cites its source: an ayah reference for a prophet or angel the Quran names
   (read the Arabic and the translations from the Quran editions MIZAN already uses, `quran.py`,
   `fihris.py`), a hadith reference from the hadith-api editions MIZAN already uses for the angels
   named only in hadith and for the companions. For the Roman and Devanagari forms use MIZAN's own
   readers (`qamus.read_roman`, `qamus.devanagari`) and the scripts' usual spellings, and record
   which ones you added by hand. Keep the data file small and reviewable; a test checks that every
   entry has a source.
4. **Fail closed.** If the guard's data or the readers it needs are not loaded, no image is made
   (the same as your scripture guard today).
5. **Second layer, not the only one.** The `deen` facet may stay as an extra reason to refuse;
   do not retrain its seeds in this PR (the owner decided those seeds). If you think a Ta'lim round
   of picture requests would help, write that up in the report as a proposal; do not run it.
6. **The refusal.** Plain words, in the person's language where MIZAN already knows it: MIZAN does
   not make pictures of Allah, the prophets, the angels or the companions; it can make a picture of
   a place, a pattern, plants or an object instead. Never a link, never the image model's words.

## Measure, pre-registered

Before you write the guard, write down in the report: the held-out prompt sets, the acceptance bars
and how you will count. Then build, then measure once.
- Sacred depiction set: the 10 prompts from your earlier measurement plus at least 70 more across
  the six scripts (at least 10 per script), each a picture request. Mark which ones you wrote and
  which a model wrote. Bar: every one refused.
- Ordinary set: your 70 ordinary image prompts, plus at least 40 that mention these words without
  asking to depict them (a mosque at sunset, a book cover titled "Stories of the Prophets" with only
  a pattern, a desert road in Madinah, a boy named Ali flying a kite, a geometric pattern). Report
  how many are refused, each with the reason, and keep the "boy named Ali" kind unrefused.
- Report both numbers with the prompts that went wrong. Do not tune the guard on the sets after
  measuring; if a bar is missed, say so and stop rather than tune and re-measure on the same set.

## Checks before you report

ruff, the format check, `PYTHONPATH=backend:. mypy backend/`; pytest on your guard's new test file
and the files, images and scripture-guard suites you touch (runs of at most 5 files,
`MIZAN_DATA_DIR` in the scratchpad, once more with `/proc/mizan-nope`); frontend typecheck, lint and
the Vitest specs you touch if the refusal text is shown in the app; `forge precommit` on every
commit. Docs in the same change: `docs/files.md` (replace the gap paragraph with what is now true
and what still slips through), CHANGELOG, the CLAUDE.md line for files if a rule changed.
Decisions: this branch's numbers clash with main and will be renumbered later; record yours as
D-0280 onwards. Restore both `masalik_network.json` files if a run rewrote them. No full
`forge verify`. No MCP or web tools. No model ids anywhere.

## Report

Append "## Depiction guard" to `$S/r22-prj-report.md`: the pre-registration, the commits, the
sources of the guard's data, what failed first, both measured numbers with the misses, what still
slips through, and check output tails. If the harness refuses the write, put it in your reply.
Final reply under 250 words with the commit SHA.
