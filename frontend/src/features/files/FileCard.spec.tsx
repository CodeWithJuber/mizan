import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { FileCard } from "./FileCard";
import { describeFile, downloadName, formLabel, readableSize, type FileInfo } from "./fileForms";

const deck: FileInfo = {
  id: "f1",
  title: "Q3 plan",
  kind: "file",
  format: "slides",
  session_id: "chat-1",
  created_at: "2026-12-09T00:00:00+00:00",
  content_type: "application/vnd.openxmlformats-officedocument.presentationml.presentation",
  size: 45_564,
  filename: "Q3-plan.pptx",
  forms: ["pptx", "html"],
  sizes: { pptx: 45_564, html: 5_531 },
};

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("file logic", () => {
  it("says what a file is in plain words", () => {
    expect(describeFile(deck)).toBe("Slide deck · 44.5 KB");
    expect(formLabel("pptx")).toBe("PowerPoint (.pptx)");
    expect(formLabel("html")).toBe("Web page (.html)");
    expect(formLabel("xlsx")).toBe("Excel (.xlsx)");
    expect(describeFile({ ...deck, format: "spreadsheet", size: 6_200 })).toBe("Spreadsheet · 6.1 KB");
    expect(describeFile({ ...deck, format: "image", size: 180_000 })).toBe("Image · 175.8 KB");
    expect(formLabel("jpg")).toBe("JPEG image (.jpg)");
    expect(formLabel("png")).toBe("PNG image (.png)");
    expect(readableSize(0)).toBe("0 B");
    expect(readableSize(999)).toBe("999 B");
    expect(readableSize(5 * 1024 * 1024)).toBe("5.0 MB");
  });

  it("names a download as the server does, the UTF-8 name first", () => {
    expect(downloadName(`attachment; filename="Q3-plan.pptx"; filename*=UTF-8''Q3%20plan.pptx`, "x.pptx")).toBe(
      "Q3 plan.pptx",
    );
    expect(downloadName('attachment; filename="Q3-plan.pptx"', "x.pptx")).toBe("Q3-plan.pptx");
    expect(downloadName(null, "fallback.pptx")).toBe("fallback.pptx");
    // A name is a name, never a path.
    expect(downloadName(`attachment; filename*=UTF-8''..%2F..%2Fetc%2Fpasswd`, "x.pptx")).toBe("passwd");
  });
});

describe("FileCard", () => {
  it("offers the file's own form first and every other form it was made in", () => {
    render(<FileCard file={deck} />);
    expect(screen.getByText("Q3 plan")).toBeTruthy();
    expect(screen.getByText("Slide deck · 44.5 KB")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download Q3 plan as PowerPoint (.pptx)" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Download Q3 plan as Web page (.html)" })).toBeTruthy();
  });

  it("names the problem and a next step when a download fails", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ detail: { code: "file_not_found", message: "No such file of yours" } }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      })),
    );
    render(<FileCard file={deck} />);
    fireEvent.click(screen.getByRole("button", { name: "Download Q3 plan as PowerPoint (.pptx)" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("No such file of yours"));
    expect(screen.getByRole("alert").textContent).toContain("Try again");
  });
});
