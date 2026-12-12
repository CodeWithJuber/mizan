import { describe, expect, it } from "vitest";
import { MAX_TOTAL_BYTES, attachmentKind, mergeAttachments } from "./chatDocuments";

const file = (name: string, type: string, size = 10) => {
  const made = new File(["x"], name, { type });
  Object.defineProperty(made, "size", { value: size });
  return made;
};

describe("attachmentKind", () => {
  it("knows images, audio and the documents MIZAN reads", () => {
    expect(attachmentKind(file("a.png", "image/png"))).toBe("image");
    expect(attachmentKind(file("a.mp3", "audio/mpeg"))).toBe("audio");
    expect(attachmentKind(file("report.pdf", "application/pdf"))).toBe("document");
    expect(attachmentKind(file("notes.md", ""))).toBe("document"); // browsers often give no type
    expect(attachmentKind(file("rows.csv", "application/vnd.ms-excel"))).toBe("document"); // Windows' CSV type
    expect(attachmentKind(file("plain.txt", "text/plain"))).toBe("document");
  });

  it("names Word, Excel and PowerPoint as office files, and the rest as unknown", () => {
    expect(attachmentKind(file("letter.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"))).toBe("office");
    expect(attachmentKind(file("sheet.XLSX", ""))).toBe("office");
    expect(attachmentKind(file("deck.ppt", ""))).toBe("office");
    expect(attachmentKind(file("tool.exe", "application/octet-stream"))).toBe("unknown");
  });
});

describe("mergeAttachments", () => {
  it("keeps up to four images and four documents together", () => {
    const previous = [file("1.png", "image/png"), file("a.pdf", "application/pdf")];
    const added = [1, 2, 3, 4].map((n) => file(`${n}.md`, "text/markdown"));
    const { files, notes } = mergeAttachments(previous, added);
    expect(files.map((f) => f.name)).toEqual(["1.png", "a.pdf", "1.md", "2.md", "3.md"]);
    expect(notes).toEqual(["Up to 4 documents per message"]);
  });

  it("sends audio alone", () => {
    const { files } = mergeAttachments([file("a.pdf", "application/pdf")], [file("v.webm", "audio/webm")]);
    expect(files.map((f) => f.name)).toEqual(["v.webm"]);
  });

  it("refuses what would take the message over the size the server takes", () => {
    const big = (name: string) => file(name, "application/pdf", 10 * 1024 ** 2);
    const { files, notes } = mergeAttachments([big("a.pdf"), big("b.pdf"), big("c.pdf")], [big("d.pdf")]);
    expect(files.map((f) => f.name)).toEqual(["a.pdf", "b.pdf", "c.pdf"]);
    expect(notes).toEqual([`Attachments go up to ${MAX_TOTAL_BYTES / 1024 ** 2} MB in all per message`]);
    expect(mergeAttachments([], []).files).toEqual([]);
  });
});
