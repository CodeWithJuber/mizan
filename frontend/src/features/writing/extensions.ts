/**
 * The Writing editor's extensions (docs/writing.md). Markdown is the only stored
 * form (D-0048), and the editor saves `getMarkdown()` back on the first change, so
 * every kind of block a stored document can hold needs a node here: a block the
 * schema has no node for is lost on that save. The page and the round-trip test
 * (`extensions.spec.ts`) both build exactly this list.
 */
import type { AnyExtension } from "@tiptap/core";
import StarterKit from "@tiptap/starter-kit";
import { Markdown } from "@tiptap/markdown";
import { TableKit } from "@tiptap/extension-table";
import { Image } from "@tiptap/extension-image";
import { allowedLink } from "./EditorToolbar";

export function writingExtensions(): AnyExtension[] {
  return [
    StarterKit.configure({
      // A link opens only on purpose, and only to the web or an email address.
      link: { openOnClick: false, autolink: true, defaultProtocol: "https", isAllowedUri: (url) => allowedLink(url) },
    }),
    // Tables and images are kept, not offered: the toolbar has no button for either,
    // but a document that holds one (a saved chat answer, an imported file) keeps it.
    TableKit,
    // A block image. allowBase64 off: pasted HTML with a data: image is not taken in
    // (its bytes would go into the document's Markdown); an image already written in
    // the Markdown is kept as written.
    Image.configure({ allowBase64: false }),
    // GitHub-flavoured Markdown, for pipe tables.
    Markdown.configure({ markedOptions: { gfm: true } }),
  ];
}
