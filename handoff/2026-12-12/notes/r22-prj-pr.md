# Finished files: pictures off by default, sacred-figure guard, scripture in sites and exports

Branch ccr-7b6d230e-z77qst-files. Nothing here turns pictures on: `MIZAN_IMAGE_GENERATION` is off by default (D-0287) because the measured guard misses its bars (forbidden 62.2% vs 95%, allowed refused 8.6% vs 5%, animals 2 of 18; the returned picture is not checked).

## What changed
- A name of Allah, a prophet, an angel or a companion anywhere in an image request is refused, quoted or not (D-0295).
- A picture prompt is at most 1,000 characters and is read by unit so padding cannot hide a figure (D-0296; real-model probes in the report).
- Publishing a site checks every text file and every reference against MIZAN's source and fails closed (D-0297). Citation forms such as `Q 112:1` and `(112:1)` are read (D-0298).
- A Writing Word or PDF export never changes the person's words; differing quotations are listed with the source and the person chooses to replace them.
- The site tests now give the stub scripture sources (D-0299).

## Checks
ruff, format and mypy clean; the finished-files suites plus sidq, writing, runtime settings, reader eval, muqabala, hadith index and tadbir pass with a scratch data dir and with `/proc/mizan-nope`; frontend typecheck, Vitest and lint pass. Real-model tests are opt-in (`MIZAN_REAL_NLI_DIR`).

## Known limits
Arabic-only scripture check; run-time-built text is not read; animals are the weak class of the reader; an accepted over-refusal for a cover titled with a prophet's name.

### Third re-review (J3)
Linear, off-loop citation parsing; invisible characters stripped and angels named; picture requests read by fragment with the title as a lead; a bracketed number is a citation only before Quranic words. Set 3 re-measured: forbidden 62.2% (bar 95%), allowed refused 12.1% (bar 5%): both bars missed, pictures stay off. Short phrases such as "No people, no animals." are read as a person (known limit, documented in the setting and docs/files.md).

### Round 5
The strict scripture reading runs entirely in worker threads and in linear time (80 KB of "(9:30) <Arabic>" stalled the loop 21.7 s, now 73 ms); a reference that names the Quran or a surah always cites what follows it, so altered text under "Quran 9:30", "Q 9:30" or "Surah At-Tawbah 9:30" is refused again, while a bare bracketed number needs Quranic words beside it.

### Round 6
The strict scripture reading is bounded (2 at once on the server, 1 per person, the rest answer 429 `scripture_busy`; a finished reading is kept for a retry), the timing tests state what matters with margin, and `Quran 9:30.` and `Qur’an 9:30` are read as citations. Known limit: a bare `(9:30)` before a heavily rewritten ayah diluted by filler Arabic publishes (explicit references do not).
