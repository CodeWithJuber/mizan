# M6a: libraries checked by the lead on 8 Dec 2026 (use these; no Context7 call needed)

## Versions (npm view / pip index, 8 Dec 2026)
- @tiptap/react, @tiptap/pm, @tiptap/starter-kit, @tiptap/markdown: all 3.35.2, MIT, published 2026-12-07. @tiptap/markdown peers: @tiptap/core 3.35.2, @tiptap/pm 3.35.2 (so also install @tiptap/core 3.35.2). Pin exact versions.
- nh3 0.3.8 (MIT, latest on PyPI): add it to pyproject.toml with a bounded range like its neighbours.
- markdown-it-py 4.3.0 (MIT, CommonMark): ALREADY INSTALLED (required by rich>=15, which pyproject.toml lists). Use it for Markdown → HTML; add it to pyproject.toml explicitly since you import it directly.
  - Alternatives considered: Python-Markdown (BSD, not CommonMark, not installed) and mistune (BSD, not installed). Rejected because markdown-it-py is already present and follows CommonMark. Record this with `forge decide`.
  - Render with `MarkdownIt("commonmark", {"html": False})` (raw HTML in the Markdown is escaped, not passed through), then nh3.clean with an explicit tag/attribute allowlist and url_schemes {"http","https","mailto"}.

## TipTap 3 API (Context7 /ueberdosis/tiptap-docs, current docs)
```ts
import { useEditor, EditorContent } from '@tiptap/react'
import { BubbleMenu } from '@tiptap/react/menus'   // React component; no BubbleMenu extension needed
import StarterKit from '@tiptap/starter-kit'
import { Markdown } from '@tiptap/markdown'

const editor = useEditor({
  extensions: [StarterKit, Markdown],
  content: markdownText,
  contentType: 'markdown',          // initial content parsed as Markdown
  immediatelyRender: true,          // client-only app (Vite), no SSR
  shouldRerenderOnTransaction: false,
  onUpdate: ({ editor }) => scheduleSave(editor.getMarkdown()),
})
// replace all:  editor.commands.setContent(md, { contentType: 'markdown' })
// insert:       editor.commands.insertContent(md, { contentType: 'markdown' })
// a range:      editor.commands.insertContentAt({ from, to }, md, { contentType: 'markdown' })
// read:         editor.getMarkdown()
// BubbleMenu shows on selection; `shouldShow` is a prop: ({ editor, view, state, oldState, from, to }) => boolean
```
- StarterKit 3 already includes Link and Underline (configure `link: { openOnClick: false, autolink: true, protocols: ['http','https','mailto'] }`). Check that against the installed package's types before relying on it.
