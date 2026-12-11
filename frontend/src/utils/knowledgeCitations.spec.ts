import { describe, expect, it } from "vitest";
import { knowledgeHeadline, knowledgeLines } from "./knowledgeCitations";

describe("knowledgeLines", () => {
  it("keeps each cited passage with its file and page, and drops what is not one", () => {
    const lines = knowledgeLines([
      { id: "f1-0", file: "handbook.pdf", file_id: "f1", scope: "me", page: 3, passage: "24 days of leave" },
      { id: "f2-1", file: "notes.md", file_id: "f2", scope: "agent:a1", page: null, passage: "Fed at 6am" },
      { id: "x", file: "", passage: "no file" },
      "nonsense",
      null,
    ]);
    expect(lines.map((line) => [line.file, line.page, line.passage])).toEqual([
      ["handbook.pdf", 3, "24 days of leave"],
      ["notes.md", null, "Fed at 6am"],
    ]);
  });

  it("answers an empty list for anything that is not a list", () => {
    expect(knowledgeLines(undefined)).toEqual([]);
    expect(knowledgeLines({})).toEqual([]);
  });

  it("names the files in plain words", () => {
    const one = knowledgeLines([{ id: "a", file: "a.pdf", passage: "x", page: 1 }]);
    expect(knowledgeHeadline(one)).toBe("Used 1 passage from your file a.pdf");
    const many = knowledgeLines([
      { id: "a", file: "a.pdf", passage: "x" },
      { id: "b", file: "a.pdf", passage: "y" },
      { id: "c", file: "b.md", passage: "z" },
    ]);
    expect(knowledgeHeadline(many)).toBe("Used 3 passages from 2 of your files");
  });
});
