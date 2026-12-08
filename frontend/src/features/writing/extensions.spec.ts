import { afterEach, describe, expect, it } from "vitest";
import { Editor } from "@tiptap/core";
import { writingExtensions } from "./extensions";

// A stored document as a chat answer saved by "Save as document" can hold it: the
// editor saves getMarkdown() back on the first change, so whatever it cannot read
// back out is lost then.
const DOCUMENT = `# Field notes

The survey ran for **two weeks** with a [published method](https://example.org/method).

- Morning counts
- Evening counts
  - Repeated on Fridays

1. Collect
2. Compare

> The counts were made by hand.

\`\`\`python
print(sum([3, 5]))
\`\`\`

| Site | Count |
| --- | --- |
| North | 3 |
| South | 5 |

![Counts by site](https://example.org/counts.png)`;

// What the editor writes back: every block and word of DOCUMENT, differing in
// whitespace only, and only around the table (TipTap 3.35.2's table serializer):
// each cell and rule is padded to its column's width, and the table has one blank
// line more before and after it. Nothing else changes.
const SAVED = `# Field notes

The survey ran for **two weeks** with a [published method](https://example.org/method).

- Morning counts
- Evening counts
  - Repeated on Fridays

1. Collect
2. Compare

> The counts were made by hand.

\`\`\`python
print(sum([3, 5]))
\`\`\`


| Site  | Count |
| ----- | ----- |
| North | 3     |
| South | 5     |


![Counts by site](https://example.org/counts.png)`;

describe("the Writing editor's extensions", () => {
  const editors: Editor[] = [];
  const open = (markdown: string) => {
    const editor = new Editor({ extensions: writingExtensions(), content: markdown, contentType: "markdown" });
    editors.push(editor);
    return editor;
  };
  afterEach(() => editors.splice(0).forEach((editor) => editor.destroy()));

  it("give back the Markdown they read: headings, lists, code, links, quotes, tables and images", () => {
    expect(open(DOCUMENT).getMarkdown()).toBe(SAVED);
  });

  it("change nothing on a second save", () => {
    expect(open(SAVED).getMarkdown()).toBe(SAVED);
  });
});
