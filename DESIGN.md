# DESIGN.md — MIZAN

The single source of visual truth for MIZAN's web app (`frontend/`). The tokens live in
`frontend/src/index.css`; this file says how to use them. When a rule here and the code
disagree, the code is current: fix this file.

## Direction

One neutral base with the ميزان gold as the only accent: calm, readable, text-first. A
chat app people read for long stretches, often in two scripts (Latin and Arabic), in
light and dark. Colour carries meaning (state, the one primary action), never decoration.

## Tokens

All colours are OKLCH custom properties on `:root` (light) and `.dark`, read by Tailwind 4
(`@tailwindcss/vite`) and shadcn/ui. Use the token utilities (`bg-primary`, `text-brand`,
`bg-card`, `bg-muted`, `text-muted-foreground`, `border-border`), never raw palette classes
such as `text-gray-500`: `frontend/.color-ratchet.json` counts them and the count may only
go down (`npm run lint` checks it).

| Role | Token | Light | Dark |
|------|-------|-------|------|
| Page | `--background` | `oklch(0.993 0 0)` | `oklch(0.155 0 0)` |
| Text | `--foreground` | `oklch(0.18 0 0)` | `oklch(0.95 0 0)` |
| Surface | `--card`, `--popover` | `oklch(1 0 0)` | `oklch(0.195 0 0)`, `oklch(0.215 0 0)` |
| Quiet surface | `--muted`, `--secondary` | `oklch(0.965 0 0)` | `oklch(0.235 0 0)`, `oklch(0.25 0 0)` |
| Secondary text | `--muted-foreground` | `oklch(0.5 0 0)` | `oklch(0.68 0 0)` |
| Primary (gold fill) | `--primary` / `--primary-foreground` | `oklch(0.76 0.135 85)` / `oklch(0.22 0.04 75)` | `oklch(0.79 0.13 86)` / `oklch(0.2 0.035 75)` |
| Gold as text | `--brand` | `oklch(0.52 0.1 75)` (passes contrast on the light page) | `oklch(0.83 0.12 88)` |
| Hover tint | `--accent` | `oklch(0.955 0.012 90)` | `oklch(0.26 0.01 85)` |
| Lines | `--border`, `--input` | `oklch(0.915 0 0)`, `oklch(0.89 0 0)` | white at 9% and 14% |
| Focus | `--ring` | primary at 60% | primary at 55% |
| Danger | `--destructive` | `oklch(0.577 0.245 27.3)` | `oklch(0.68 0.19 22)` |
| Success | `--success` | `oklch(0.52 0.13 155)` | `oklch(0.72 0.14 155)` |
| Warning | `--warning` | `oklch(0.66 0.12 80)` | `oklch(0.8 0.13 85)` |
| Information | `--info` | `oklch(0.52 0.14 250)` | `oklch(0.72 0.12 250)` |
| Charts | `--chart-1`…`--chart-5` | gold, green, blue, red, violet | |

- **Type.** DM Sans (variable) for display and body; Amiri, then Noto Naskh Arabic, for
  Arabic and Quranic text (`--font-arabic`); IBM Plex Mono for code (`--font-mono`).
  Small sizes are `--text-micro` 12px, `--text-2xs` 13px, `--text-xxs` 14px; body is
  Tailwind's `text-sm`/`text-base`. Weights: 400 body, 500 (`font-medium`) labels and
  buttons, 600 (`font-semibold`) headings.
- **Spacing.** Tailwind's 4px scale; cards and panels pad `p-3`/`p-4`, page sections
  `space-y-4`/`space-y-6`.
- **Radius.** `--radius` 0.75rem (12px) for cards and dialogs; `rounded-md`/`rounded-lg`
  (8–10px) for buttons and inputs; `rounded-full` only for pills, badges and avatars.
- **Breakpoints.** Tailwind defaults (`sm` 640, `md` 768, `lg` 1024, `xl` 1280). Every
  screen is checked at 1280×800 and on a phone at 390×844 (the Playwright projects).

## Components

- **Library:** shadcn/ui on Base UI in `frontend/src/components/ui/` (button, card,
  dialog, sheet, select, tabs, tooltip, command, sidebar, …). Reuse these; do not
  hand-roll a dialog, menu or select.
- **Buttons:** `default` (gold fill) for the one primary action of a view; `outline` for
  secondary; `ghost` for quiet actions in toolbars and lists; `destructive` (red text and
  a red outline on the surface, no fill) for deleting or denying. Red text on a red tint
  fails contrast (3.98:1 light, 4.45:1 dark): new UI puts normal text on a tint. Older
  red-on-red spots not yet changed: the `destructive` badge (`ui/badge.tsx`), connector
  `ToneBadge`, Standup's blocked chip, run-record marks, and the error boxes in Knowledge,
  the agent dialog and the project workspace (a chat's error boxes put foreground text on
  the tint, and the approval card's Deny is the outline button). Sizes `xs` 24px, `sm`
  28px, `default` 32px, `lg` 36px. States come from the component: hover, `focus-visible` ring, `disabled` at 50%.
- **Status:** `ToneBadge`-style pills with the semantic tokens (success, warning,
  destructive, info, muted), always with a word, never colour alone.
- **Heavy parts load on demand:** CodeMirror, xterm, Sandpack, recharts, Shiki, KaTeX and
  the Writing editor (TipTap) load with the route or answer that needs them; the entry bundle stays under
  `frontend/.size-limit.json`.
- **Layout:** seven-item sidebar (Chat, Code, Agents, Library, Tasks, Connectors, Settings; the
  Verifier is a tab under Agents). A place's own title is an `h1` in `text-lg sm:text-xl`
  with the phone's menu button beside it (`PageHeader`, `SectionLayout`, Settings). A page
  inside a section or Settings draws its title as an `h2` (`PageHeader sub`, or the
  `page-header` / `page-title` / `page-description` utilities, which match it) with no
  second line or menu button. Content in `page-body`; chat messages sit in
  `.chat-message-container` and the composer is centred at `max-w-3xl`.
- **Settings menu:** groups with sentence-case labels, a menu that scrolls inside itself
  (never the page), and on a phone one **Settings page** picker in place of the links.

## Do / Don't

- Do use one gold primary action per view and neutral everything else.
- Do show what MIZAN checked (sources, Isnad grades, tool steps) in muted, foldable
  rows under the answer, not as banners.
- Do render Quran and hadith text in `--font-arabic`, right to left, never re-typeset
  by the model, and never read aloud by text-to-speech.
- Do give every empty state a plain sentence and a next step, and every error the field,
  the problem and a fix.
- Don't add a second accent colour, a gradient, glow, gradient text or decorative
  emoji.
- Don't use raw Tailwind palette classes or hex values in components.
- Don't pulse or animate status; motion is short (≤ 200 ms) and stops under
  `prefers-reduced-motion`. A run that waits for the person shows a still icon and
  words ("Waiting for your approval", the sidebar's "Needs you"), never a spinner or
  shimmering text; a spinner is only for a step that is working.
- Don't put an uppercase, letter-spaced label where a sentence-case one reads.

## Accessibility baseline

Body text at least 4.5:1 against its background, large text and controls 3:1 (`--brand`
exists so gold text passes on the light page); a visible `focus-visible` ring on every
interactive element; tap targets at least 24×24 px; a label on every input; alt text on
images; keyboard reachable menus and dialogs; `aria-live="polite"` for run status (the
run timeline, the composer) and toasts. axe runs in the Playwright specs for agents,
coding, connectors, the smoke pages, Standup, the Cookbook and Writing, on desktop and
phone; colour contrast is checked in the Cookbook, the chat page, the project view, the
coding home and the agent-run spec (`e2e/agent-run.spec.ts`: a waiting approval, a stopped
and a failed run, a plan's choices), and with the composer's "+" menu and connectors panel
open (`e2e/composer.spec.ts`).

## References

- Tokens: `frontend/src/index.css`; components: `frontend/src/components/ui/`.
- Engineering rules for UI: `AGENTS.md` (UI, AI interfaces & design quality).
- Checks: `npm run lint` (colour ratchet), `npm run size`, `npm run e2e`.
