import { describe, expect, it } from "vitest";
import { WritingError, downloadName, hasResearch, writingError } from "./api";

describe("writingError", () => {
  it("reads the code and message of a Writing refusal", () => {
    const error = writingError(409, {
      detail: { code: "edited_elsewhere", message: "This document was changed elsewhere", updated: "2026-12-08T10:00:01.000000+00:00" },
      error: { code: "conflict", status: 409, message: "The request is not valid" },
    });
    expect(error).toBeInstanceOf(WritingError);
    expect(error.status).toBe(409);
    expect(error.code).toBe("edited_elsewhere");
    expect(error.message).toBe("This document was changed elsewhere");
    expect(error.updated).toBe("2026-12-08T10:00:01.000000+00:00");
  });

  it("reads a plain sentence and the envelope's code", () => {
    const error = writingError(404, { detail: "No such document of yours", error: { code: "not_found", status: 404, message: "No such document of yours" } });
    expect(error.code).toBe("not_found");
    expect(error.message).toBe("No such document of yours");
  });

  it("names the field of a validation error", () => {
    const error = writingError(422, { detail: [{ loc: ["body", "selection"], msg: "String should have at most 8000 characters" }] });
    expect(error.message).toBe("selection: String should have at most 8000 characters");
  });

  it("says something useful when the body is not JSON", () => {
    expect(writingError(502, null).message).toBe("Request failed (502)");
  });
});

describe("downloadName", () => {
  it("prefers the UTF-8 name", () => {
    const header = `attachment; filename="notes.md"; filename*=UTF-8''%D9%85%D9%8A%D8%B2%D8%A7%D9%86.md`;
    expect(downloadName(header, "ignored", "md")).toBe("ميزان.md");
  });

  it("falls back to the plain name, then to the title", () => {
    expect(downloadName('attachment; filename="notes.html"', "x", "html")).toBe("notes.html");
    expect(downloadName(null, "  ", "md")).toBe("document.md");
    expect(downloadName("attachment; filename*=UTF-8''%E0%A4%A", "My notes", "md")).toBe("My notes.md");
  });

  it("names a Word or PDF export after the title when the server gives no name", () => {
    expect(downloadName(null, "Plan", "docx")).toBe("Plan.docx");
    expect(downloadName('attachment; filename="Plan.pdf"', "x", "pdf")).toBe("Plan.pdf");
  });
});

describe("hasResearch", () => {
  it("is true only for an answer with a research report", () => {
    expect(hasResearch({ research: { angles: [], sources: [{ url: "https://example.org", title: "x", angle: "a1" }] } })).toBe(true);
    expect(hasResearch({ research: { angles: [], sources: [] } })).toBe(true);
    expect(hasResearch({ research: null })).toBe(false);
    expect(hasResearch({ research: { sources: "x" } })).toBe(false);
    expect(hasResearch({ model: "m" })).toBe(false);
    expect(hasResearch(undefined)).toBe(false);
  });
});
