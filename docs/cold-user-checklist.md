# Cold-user confusion checklist

Scripted pass for a first-time user who has never seen MIZAN. Run on desktop
(1280×800) and phone (390×844), light and dark. Each step must be answerable
from the screen alone; a step that needs explaining is a defect, not a
training gap. Automated anchors: `VerifierDemoPage.spec.tsx`,
`DaftarPanel.spec.tsx`, `SidebarPlaces.spec.tsx`, `contrast.spec.ts`.

## Sidebar
- [ ] Seven places, plain words: Chat, Code, Agents, Library, Tasks,
      Verifier, Settings. The open place is lit and announced
      (`aria-current="page"`).
- [ ] Tab through the sidebar: every place shows a visible focus ring.

## Verifier (`/agents/verifier`, Agents → Verifier; `/verifier` still opens it)
- [ ] One next action only: "Run verification" (the single gold button).
- [ ] Before running, the empty state says what will appear and what to press.
- [ ] The demo is prefilled; running it needs no typing and no account key.
- [ ] While running: button disabled, "Verifying…" announced (`role=status`).
- [ ] Verdict first, then claims with ✅/📋/❌ tags, evidence, morphology,
      chain status. Arabic excerpt and root read right-to-left in Amiri.
- [ ] Error names the field/problem and the fix; the form keeps its values.

## Daftar (Library → Memory)
- [ ] Loading says "Loading your ledger…", never a false empty state.
- [ ] Load failure shows an inline error with "Try again", not only a toast.
- [ ] Empty state gives the next step ("Add one above with Remember this…").
- [ ] Every input has a label (search, remember, tags, topic); دفتر is RTL.
- [ ] Hinglish/Roman Urdu/Arabic entry text renders in its own direction
      (`dir="auto"`) without breaking the row.

## Accessibility floor (DESIGN.md)
- [ ] Body text ≥ 4.5:1 in light and dark (deterministic: `contrast.spec.ts`).
- [ ] Tap targets ≥ 24×24 px (buttons/tabs here are ≥ 36 px tall).
- [ ] Status is never colour alone: badges and verdicts carry words.
