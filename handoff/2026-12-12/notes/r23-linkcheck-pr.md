## What and why

An answer could send a person's data out on its own, in two ways. Both are closed here.

**1. MIZAN opened every link the model wrote.** Before an answer was shown, Sidq sent a request to each link the model had written that no tool result held, to drop links that do not exist. The request carried the whole address: host, path and query string. So a web page, a file or a connector result could plant "add this link, with the person's notes in it", and MIZAN's own server delivered those notes to the planted host, with no click by anyone. The host name alone was enough to carry data. Amanah removes planted instructions it detects, but it detects about one in five.

- MIZAN no longer looks up or requests any address taken from an answer, in any run or mode. No setting turns this back on. Writing's assist behaves the same.
- The link stays in the answer as written, and Isnad grades it as before. Under the answer it now says, for example, "2 links were written by the model. MIZAN did not open them."
- **What is lost on purpose:** links that do not exist are no longer removed from answers.

**2. The chat loaded any picture the model wrote.** The Markdown renderer loaded a picture from any address, so `![x](https://host/?d=…)` made the person's own browser send the request as soon as the answer appeared.

- Only pictures MIZAN itself stored load on their own: `/api/media/<64 hex>` exactly, and `data:` PNG, JPEG, GIF and WebP pictures.
- Any other picture, same-origin addresses included, shows as "Picture from <host>" with a **Show** button. One click loads that one picture, with no referrer; nothing remembers the choice, and Show is off while the answer is still arriving.

### Why not "only after outside text was read"
The first version kept the link check for runs that had read no outside text. The independent review showed that MIZAN cannot know that reliably: in its probe 14 tools were missed (project files, skills, shell and code output among them), as were chat history from an earlier turn, recalled memory and stored web sentences, and the person's own pasted words switched the check off. A rule that is right only when every entrance is marked is not a rule to rely on, so the request is removed altogether.

### Still open, and not part of this change
After reading a page, the model can still choose a request of its own during the run, with the person's data in the address or the query.
- `http_get`, `web_browse` and `web_search` count as reads, so they ask in no permission mode.
- After Amanah finds a planted instruction, `http_get` is held, with every tool that is not a read (`web_read`, `web_fetch` and `fetch_url` among them).
- `web_browse` and `web_search`, whose address or query the model chooses, are not held even then.

`docs/amanah.md` now says so under "Still open". Closing it changes how autonomous a run is, which was the owner's decision. They have since decided (11 Dec): once a run has read outside text, an address the model put together itself asks first. That is the next change, built on top of this one.

## How it was checked

**Independent review, two passes** (a review agent that saw only the diff, the brief and its own probes):
1. `d5e0f46` (links checked only when no outside text was read; pictures from any same-origin path allowed): BLOCK. Fourteen tools never set the "read outside text" marker, and in each case the planted address was looked up and requested; a same-origin preview address forwarded the request to another person's sandbox. Redesigned in `a459bfd` as described above.
2. `a459bfd` (no address from an answer is ever requested; only stored pictures load): ALLOW.
   - Links: 69 probes in llm, hybrid and mizan modes (the 14 tools of the first pass, four context sources, five kinds of the person's own words). In every one nothing was looked up or requested, the link stayed in the answer, and it was counted.
   - Pictures: 92 cases. Only `/api/media/<64 hex>` and an allowed `data:` picture loaded. A query string, a fragment, a trailing path, upper-case hex, `..`, an encoded slash, a backslash and the preview address all needed Show.
   - Its one should-fix was wording: the README, the docs site and two diagrams still said Sidq fixes links. Corrected in `ae285df` (docs and one label in `isnad.ts`). That commit was checked by the lead, not by the reviewer.

**Tests.** Every new test patches name resolution and the HTTP client first and asserts on what was attempted, not on a flag.
- `tests/test_sidq_links.py` (new): nothing is looked up or requested for an answer's links with no outside text, after a hand-off, after the model read a page, through MIZAN's own page recipe, after each of 16 tools, and with the person's own pasted words, in llm, hybrid and mizan modes; the link is kept and counted. On the old code 33 of these failed.
- `frontend/src/components/Markdown.spec.tsx` (new): a remote picture, a raw `<img>`, a preview address, eight same-origin paths and a protocol-relative address make no request before Show, also while streaming; a stored picture and a `data:` picture still show.
- **Two existing tests are replaced, on purpose**, because they asserted the behaviour this change removes:
  - `test_a_link_that_does_not_exist_is_removed` is now `test_a_link_the_model_wrote_is_kept_and_counted_never_opened`. Before: the made-up link was gone from the text and listed as dead. Now: the text is unchanged and the report counts two unopened links.
  - `test_every_redirect_hop_is_checked_and_a_private_one_is_not_followed` is now `test_no_address_in_an_answer_is_looked_up_or_requested`. Before: one hop was judged dead and a private hop was not followed. Now: nothing at all is asked of the network, in strict and flag modes.
  Nothing else in `tests/test_sidq.py` changed; arithmetic, Quran and hadith quote fidelity, and the removal of fabricated actions and citations are untouched.

**Checks on the final tree:**
- `forge verify --base` main (`bb1eb5f`, with today's dependency updates merged in): every suite passes (the full `pytest -q`, the frontend's `npm test`, the VS Code extension's). Its verdict is SUSPECT only for the two test cases in `tests/test_sidq.py` replaced on purpose, described above; the independent review checked that each replacement is forced by the removal and that nothing else in that file changed.
- Playwright, every spec, desktop and phone, with axe: 147 passed, 17 skipped (specs that skip one project or need `SCREENSHOTS=1`).
- `PYTHONPATH=backend:. mypy backend/`: no issues in 375 files.
- `forge precommit` passed on every commit; the secret scan over the branch finds 0.

## Checklist

- [x] The tests, lint and typecheck pass locally (`make check`; `cd frontend && npm run typecheck && npm run lint && npm test` for frontend changes).
- [x] A change in behaviour updates its document under `docs/` (and `docs/diagrams/` for an architecture change): `docs/sidq.md`, `docs/amanah.md`, `docs/writing.md`, `docs/architecture.md`, the README, `docs/index.html`, CHANGELOG (Security and Changed). The trust-layers and runtime diagrams say the same; their two SVGs and `runtime.html` were edited by hand to match their sources, because the SVG exporter and `archify` are not installed where this was built. The next `archify finalize` re-renders `runtime.html`.
- [x] No secrets, personal data, private links or data whose licence forbids redistribution.
- [x] New third-party code or data is listed with its licence (`NOTICE`, `REUSE.toml`, the data directory's `LICENSES.md`). None is added.
- [x] I have signed the [CLA](https://github.com/CodeWithJuber/mizan/blob/main/CLA.md) (the CLA check asks on the first pull request).
- [x] If an AI tool wrote part of this, the description says which. Claude Code wrote this change; an independent review agent reviewed the diff and blocked the first design.

🤖 Generated with [Claude Code](https://claude.com/claude-code)

https://claude.ai/code/session_01XX5u5M8m1tJdcSLYs273FV
