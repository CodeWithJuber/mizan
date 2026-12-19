import { afterEach, describe, expect, it } from "vitest";
import { cleanup, render } from "@testing-library/react";
import { PasswordInput } from "./PasswordInput";

// Browsers ignore autocomplete="off" on a password box and fill the saved login into it
// (MDN, "How to turn off form autocompletion"); a key field must ask for new-password.
describe("PasswordInput", () => {
  afterEach(cleanup);

  it("keeps a saved login out of a key field", () => {
    const { container } = render(<PasswordInput id="key" value="" onChange={() => {}} autoComplete="off" />);
    const input = container.querySelector("input#key")!;
    expect(input.getAttribute("autocomplete")).toBe("new-password");
    expect(input.getAttribute("data-1p-ignore")).toBe("true");
    expect(input.getAttribute("data-lpignore")).toBe("true");
    expect(input.getAttribute("data-bwignore")).toBe("true");
  });

  it("still lets the sign-in password be filled", () => {
    const { container } = render(<PasswordInput id="pw" value="" onChange={() => {}} autoComplete="current-password" />);
    const input = container.querySelector("input#pw")!;
    expect(input.getAttribute("autocomplete")).toBe("current-password");
    expect(input.hasAttribute("data-1p-ignore")).toBe(false);
  });
});
