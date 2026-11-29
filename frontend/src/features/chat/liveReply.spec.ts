import { describe, expect, it } from "vitest";
import { StreamBuffer, streamInto } from "../../utils/streaming";
import { setLiveText, useLiveText } from "./liveStore";

/** The live reply as the chat shows it: chunks through a StreamBuffer into liveStore. */
function liveReply() {
  setLiveText("");
  const buffer = new StreamBuffer(setLiveText);
  return { buffer, text: () => useLiveText.getState().text };
}

describe("the live reply", () => {
  it("drops a withdrawn draft on chat_retract and keeps what came before it", () => {
    const { buffer, text } = liveReply();
    streamInto(buffer, { type: "chat_stream", chunk: "Step done.\n" });
    streamInto(buffer, { type: "chat_stream", chunk: "Draft " });
    streamInto(buffer, { type: "chat_stream", chunk: "answer." });
    expect(buffer.getText()).toBe("Step done.\nDraft answer.");
    // The retract is shown at once, not on the next animation frame.
    streamInto(buffer, { type: "chat_retract", characters: "Draft answer.".length });
    expect(text()).toBe("Step done.\n");
    streamInto(buffer, { type: "chat_stream", chunk: "Checked answer." });
    expect(buffer.finalize()).toBe("Step done.\nChecked answer.");
    expect(text()).toBe("Step done.\nChecked answer.");
  });

  it("counts a retract in code points, as the server does", () => {
    const { buffer, text } = liveReply();
    streamInto(buffer, { type: "chat_stream", chunk: "السلام " });
    streamInto(buffer, { type: "chat_stream", chunk: "draft 🙂" });
    streamInto(buffer, { type: "chat_retract", characters: Array.from("draft 🙂").length });
    expect(text()).toBe("السلام ");
  });

  it("ignores a retract with nothing to drop and never goes below empty", () => {
    const { buffer, text } = liveReply();
    streamInto(buffer, { type: "chat_stream", chunk: "kept" });
    streamInto(buffer, { type: "chat_retract", characters: 0 });
    streamInto(buffer, { type: "chat_retract", characters: "not a number" });
    expect(buffer.getText()).toBe("kept");
    streamInto(buffer, { type: "chat_retract", characters: 99 });
    expect(text()).toBe("");
  });
});
