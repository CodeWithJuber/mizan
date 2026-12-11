import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render, screen } from "@testing-library/react";
import { Dialog, DialogContent, DialogTitle } from "./dialog";

afterEach(cleanup);

describe("DialogContent", () => {
  it("never grows past the screen: it scrolls inside instead (a phone is 844 px tall)", () => {
    render(
      <Dialog open>
        <DialogContent>
          <DialogTitle>Long</DialogTitle>
          <p>Many fields</p>
        </DialogContent>
      </Dialog>,
    );
    const popup = screen.getByRole("dialog");
    expect(popup.className).toContain("max-h-[calc(100dvh-2rem)]");
    expect(popup.className).toContain("overflow-y-auto");
  });

  it("lets a dialog that scrolls its own body keep the frame still", () => {
    render(
      <Dialog open>
        <DialogContent className="overflow-hidden">
          <DialogTitle>Own scroll</DialogTitle>
        </DialogContent>
      </Dialog>,
    );
    const popup = screen.getByRole("dialog");
    expect(popup.className).toContain("overflow-hidden");
    expect(popup.className).not.toContain("overflow-y-auto");
    expect(popup.className).toContain("max-h-[calc(100dvh-2rem)]");
  });
});
