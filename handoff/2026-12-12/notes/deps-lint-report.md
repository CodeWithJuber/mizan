# oxlint 1.95.0: the twelve new react findings, fixed in code

Worktree `/home/user/wt/mizan-deps`, branch `ccr-7b6d230e-z77qst-deps`, from main `f55708a`.
Nothing in `.oxlintrc.json`, `--max-warnings` or any `oxlint-disable` comment changed.

## Counts (`oxlint --max-warnings 162 -f unix src e2e`)

| | before (main f55708a) | after |
|---|---|---|
| oxlint 1.90.0 (repo pin) | 155 | 155 (same findings; two exhaustive-deps lines only moved) |
| oxlint 1.95.0 | 165, exit 1 | **153**, exit 0 |

The 1.95 diff before/after is exactly the twelve findings named in the brief. The two findings 1.95
dropped (`WordFamilyGraph.tsx` prefer-tag-over-role, `codeArtifact.test.ts` globals) are untouched.

## Each finding and its fix

### ChatProvider.tsx (`frontend/src/features/chat/ChatProvider.tsx`)

**react(immutability) at 513:5, 1190:7, 1256:5, 1350:5: writes to `sessionIdRef.current`.**
1.95's message: "Modifying a value previously passed as an argument to a hook". The cause: four
callbacks above the declaration (`answerElicitation`, `bindChatWorkspace`, `eventSession`,
`selectWorkspace`, lines 301-344) read `sessionIdRef` before `const sessionIdRef = useRef(...)` at line
411. The compiler sees a hoisted binding of unknown type, not a ref, captured by functions passed to
`useCallback`, so later writes count as mutating a frozen value. Fix: declare `sessionIdRef` next to
the `sessionId` state it mirrors (line 275). All four findings go; no other line changes. Probed in a
scratch copy first: moving the declaration alone clears all four.

**react(refs) at 1096:15 `authEpochRef.current = authRevision`, 1144:21 `recoveryHistoryRef.current = …`,
1269:21 `startNewSessionRef.current = startNewSession`.** Render-phase writes. Each now happens in a
`useLayoutEffect` with the value as its dependency. Readers checked first; none reads during render:
- `authEpochRef`: read only inside `loadChatHistory` (async, line 1101/1103).
- `recoveryHistoryRef`: read only by `useChatRecovery`'s `readHistory`, called after the run-state
  fetch resolves (`hooks/useChatRecovery.ts:58`, `utils/chatRecovery.ts:109`).
- `startNewSessionRef`: read in the stream handler (`/new` command), in `deleteSession` after its
  DELETE, and in the restore effect's `onMissing` after the history fetch.
No component in `src` has a `useLayoutEffect` of its own, and layout effects run before every
passive effect of the same commit, so every reader sees the committed value.

**react(immutability) 1649:3 and react(refs) 1649:9, `latest.current = {…}`.** Two causes: the steering
effect (line 1630) used `latest` before its declaration (line 1644), so the compiler did not know it
was a ref ("rename it to end in Ref" hint), and the write happened during render. Fix: declare `latest`
above the steering effect and update it in a `useLayoutEffect` with no dependency list (every commit),
the "latest ref" pattern. The steering effect is passive, so it still reads the closures of the
render that committed. Probed: wrapping the write without moving the declaration leaves the
immutability finding, so the move is needed.

### DebugCompare.tsx (`frontend/src/components/DebugCompare.tsx`)

**react(set-state-in-effect) 353:7, `setPrompt(initialPrompt)` in the second effect.** A real
synchronous setState in an effect: when the status said enabled, the effect set the prompt and
`compare()` set `busy`/`error`, one extra render after the status render. Fix: the status response is
the event that causes it, so the initial prompt is handled there. An effect event (`useEffectEvent`,
React 19.3) `onStatus(on)` sets `enabled` and, when on and a chat prompt is waiting, sets the prompt,
calls `onPromptUsed` and starts the comparison, all in the one render. The mount effect calls it from
the status promise, behind a `current` flag cleared by its cleanup (React's fetch-in-effect pattern),
so StrictMode's double mount runs the comparison once. The `eslint-disable-next-line
react-hooks/exhaustive-deps` the old effect needed is gone.

One path is dropped on purpose: a prompt that arrives *after* the status is known, while the page
stays mounted. It cannot happen in the app: `setDebugPrompt` is called only from `ChatThread.onCompare`
(`features/chat/ChatThread.tsx:103`), which then navigates to `/settings/developer/debug`; `ChatThread`
renders only in `ChatPage` and `ProjectView`, never beside `DebugPage`, so the prompt is always there
when `DebugCompare` mounts. Keeping that path would need a synchronous setState in an effect again.

**react(set-state-in-effect) 348:5, `loadHistory()` in the mount effect.** Analyzer imprecision:
1.95 counts a setState after `await` inside an async function as synchronous (probed: an async
`loadHistory` with no try/catch and `setHistory` only after `await` is still flagged; `api.get` is
itself `async`, so it never throws synchronously). Fix: `loadHistory` written as the same promise
chain (`get → runs ?? [] → catch → [] → setHistory`), which the analyzer reads correctly. Same result
for success, rejection and a malformed body.

### MemoryPage.tsx (`frontend/src/pages/MemoryPage.tsx`)

**react(set-state-in-effect) 47:10, `void load("", "all")` on mount.** The same imprecision as 348:5
(setState only after `await`). Fix: `load` returns `request.then(set records, clear error).catch(set
error)`; same two branches (query → POST `/memory/query`, else GET `/memory/list`), same state on
success and failure. The page still loads on mount.

## Tests added (none covered these files before)

No Vitest spec touched ChatProvider, DebugCompare or MemoryPage, and no e2e spec opens the debug page.
All 18 new tests were run on main's code first (all passed), then on the fix (all pass):

- `frontend/src/features/chat/ChatProvider.spec.tsx` (9): opens the last chat; the restored chat's run
  check reads saved history (recoveryHistoryRef); a stored chat gone from the server starts a new one
  (startNewSessionRef); switching chats then reloading reads the chat now open (sessionIdRef); a new
  chat is empty under a new id; deleting the open chat opens a new one (startNewSessionRef); after
  another person signs in, a new chat is read with their token; older history loads before the oldest
  message using actions handed out on the first render (latest); a message kept for "later" goes out
  with the words typed once the run ends (latest + the steering effect).
- `frontend/src/components/DebugCompare.spec.tsx` (6): history on open; a chat prompt runs once and is
  handed back (under StrictMode); the chat prompt replaces words typed before the status arrives;
  nothing runs while debug mode is off, or when the status cannot be read; nothing runs without a prompt.
- `frontend/src/pages/MemoryPage.spec.tsx` (3): opens with the records; a failed load says so and Try
  again clears it; search sends the words and the kind.

Mutation check (each break applied alone, spec run, file restored): startNewSessionRef never set → 2
fail; recoveryHistoryRef never set → 2 fail; `latest` never updated → 2 fail; sessionIdRef not set on
switch → 1 fails; DebugCompare without the stale-status flag → StrictMode test fails (double run);
prompt not put back → 1 fails; MemoryPage error not cleared → 1 fails. `authEpochRef` never updated is
**not** caught: every history load also checks the token and the chat id, and an auth change always
opens a new chat id, so the epoch check is redundant in practice and no test can tell the two apart.

## Gates (all in `/home/user/wt/mizan-deps/frontend`, after `npm ci`)

- `npx -y oxlint@1.95.0 --max-warnings 162 src e2e`: `153 problems`, exit 0 (re-run on the commit).
- `npm run typecheck`: `tsc --noEmit`, exit 0.
- `npm run lint` (repo pin 1.90.0): 155 warnings, `Raw palette colour classes: 1526 (allowed 1526).`, exit 0.
- `npm test`: `Test Files 36 passed (36)`, `Tests 259 passed (259)`, exit 0.
- `npm run build`: `✓ built in 1.81s`, exit 0 (the usual >500 kB chunk notice).
- `npm run size`: all budgets pass: app shell 172.19/190 kB, chat 60.31/70, code 34.8/35, merge 8.93/12,
  styles 33.5/40; exit 0.
- `npm run e2e -- --trace off`, all specs, desktop and phone: `85 passed (4.2m)`, `17 skipped`, exit 0.
  The skips are by design: `screens.spec.ts` (16, only with `SCREENSHOTS=1`) and the phone-only drawer
  test on desktop (1). There are no files named chat or debug specs; the chat is covered by
  `smoke.spec.ts` (streams, Stop, approval, chat link after reload), `coding-home.spec.ts` (Sessions menu
  new/switch, effort, run record), `research.spec.ts`, `coding.spec.ts`. **No e2e spec opens the debug
  page**; DebugCompare is covered only by the new Vitest spec.
  Run as: `npx playwright test --config <scratchpad>/pw/playwright.local.config.ts --trace off`, a
  scratch config that imports the repo's config and sets `launchOptions.executablePath:
  /opt/pw-browsers/chromium` (Playwright 1.65.1 wants chromium-1255, 1243 is installed) and its own ports
  18765/14173 so it cannot reuse another checkout's server. Nothing installed, repo config unchanged.

## Commit

`c47bec1 fix(frontend): satisfy oxlint 1.95's react rules without changing behaviour` on
`ccr-7b6d230e-z77qst-deps`, 6 files (3 changed, 3 new specs), the two trailers last. Not pushed. No
CHANGELOG entry (no behaviour change). No git hooks are installed in this clone (only samples); nothing
skipped.

## Open items

- `authEpochRef`'s check cannot be told apart by any test (see the mutation check). It stays, now set at
  commit.
- DebugCompare no longer reacts to an `initialPrompt` that changes after the status is known; it is not
  reachable today (reasoning above). If a later caller sets the prompt while the page is open, it needs
  a new way in (for example a `key` on `DebugCompare`).
- The 348:5 and 47:10 findings come from 1.95 treating setState after `await` as synchronous. The
  promise-chain rewrite is equivalent, not a workaround of a real cascade; if that bothers a reviewer,
  it is the one place to argue "false positive", but the rewrite does not make the code worse.
- The session's primary directory switched to `/home/user/wt/mizan-writing` mid-task; all work stayed in
  `/home/user/wt/mizan-deps` as briefed, by absolute path. Nothing touched another worktree.
