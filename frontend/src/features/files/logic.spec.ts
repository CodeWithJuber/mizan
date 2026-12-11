import { describe, expect, it } from "vitest";
import { downloadName, previewKind, typeWord, type FileItem } from "./logic";

const item = (over: Partial<FileItem>): FileItem => ({
  kind: "artifact", id: "a1", title: "Landing page", type: "html", language: null, version: 2,
  chat_id: "c1", chat_open: true, updated: "2026-12-09T10:00:00+00:00", ...over,
});

describe("previewKind", () => {
  it("previews an artifact as what it is and a saved document as Markdown", () => {
    expect(previewKind(item({}))).toBe("html");
    expect(previewKind(item({ type: "image" }))).toBe("image");
    expect(previewKind(item({ kind: "document", type: "markdown" }))).toBe("markdown");
    expect(previewKind(item({ type: "something-new" }))).toBe("code"); // shown as text, never run as a page
  });
});

describe("typeWord", () => {
  it("names each kind of file in words", () => {
    expect(typeWord(item({}))).toBe("Web page");
    expect(typeWord(item({ type: "code", language: "python" }))).toBe("Code (python)");
    expect(typeWord(item({ type: "code" }))).toBe("Code");
    expect(typeWord(item({ type: "markdown" }))).toBe("Markdown");
    expect(typeWord(item({ type: "image" }))).toBe("Image");
    expect(typeWord(item({ kind: "document", type: "markdown" }))).toBe("Saved document");
  });
});

describe("downloadName", () => {
  it("names the file after its title with the right extension", () => {
    expect(downloadName(item({}), "<p>Hi</p>")).toBe("Landing_page.html");
    expect(downloadName(item({ type: "code", language: "python", title: "fit model" }), "print(1)")).toBe("fit_model.py");
    expect(downloadName(item({ type: "image", title: "chart" }), "data:image/jpeg;base64,AAAA")).toBe("chart.jpg");
    expect(downloadName(item({ kind: "document", type: "markdown", title: "Trip / plan" }), "# Trip")).toBe("Trip___plan.md");
    expect(downloadName(item({ kind: "document", type: "markdown", title: "" }), "")).toBe("document.md");
  });
});
