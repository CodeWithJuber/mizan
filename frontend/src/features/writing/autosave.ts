/**
 * Autosave for a Writing document: 1.5 s after the last keystroke the draft is
 * saved with the `updated` it was read at (If-Match). One save at a time; words
 * typed while one is out are sent right after it. A 409 `edited_elsewhere`
 * stops saving until the person reloads the newer text or keeps theirs.
 * No React here: the editor feeds it drafts and shows its state.
 */

export interface Draft {
  title: string;
  markdown: string;
}

export interface Saved extends Draft {
  updated: string;
}

export type SaveStatus = "saved" | "pending" | "saving" | "conflict" | "error";

export interface SaveState {
  status: SaveStatus;
  /** `error`: what went wrong, in words. */
  message?: string;
  /** `conflict`: when the newer text was saved elsewhere. */
  theirs?: string;
}

export interface SaveFailure {
  conflict: boolean;
  message: string;
  updated?: string;
}

export interface AutosaveOptions {
  /** Save the draft if the document is still at `expected`; resolves with what was saved. */
  save: (draft: Draft, expected: string) => Promise<Saved>;
  /** Turns a failed save into a conflict or an error the person can read. */
  failure: (error: unknown) => SaveFailure;
  onState: (state: SaveState) => void;
  delay?: number;
}

export const SAVE_DELAY = 1500;

const same = (a: Draft, b: Draft) => a.title === b.title && a.markdown === b.markdown;

export function statusWords(state: SaveState): string {
  switch (state.status) {
    case "saved":
      return "Saved";
    case "pending":
      return "Unsaved changes";
    case "saving":
      return "Saving…";
    case "conflict":
      return "Edited elsewhere: reload or keep yours";
    case "error":
      return `Not saved: ${state.message ?? "the server could not be reached"}`;
  }
}

export class Autosave {
  private saved: Draft;
  private latest: Draft;
  private expected: string;
  private timer: ReturnType<typeof setTimeout> | null = null;
  private inFlight: Promise<void> | null = null;
  private again = false;
  private state: SaveState = { status: "saved" };
  private readonly delay: number;

  constructor(start: Saved, private readonly options: AutosaveOptions) {
    this.saved = { title: start.title, markdown: start.markdown };
    this.latest = this.saved;
    this.expected = start.updated;
    this.delay = options.delay ?? SAVE_DELAY;
  }

  get current(): SaveState {
    return this.state;
  }

  /** The If-Match the next save sends. */
  get version(): string {
    return this.expected;
  }

  /** The person changed the title or the text. */
  edit(draft: Draft): void {
    this.latest = { title: draft.title, markdown: draft.markdown };
    if (this.state.status === "conflict") return; // kept for "keep yours"
    this.clear();
    if (same(this.latest, this.saved) && !this.inFlight) {
      this.set({ status: "saved" });
      return;
    }
    if (!this.inFlight) this.set({ status: "pending" });
    this.timer = setTimeout(() => {
      this.timer = null;
      void this.send();
    }, this.delay);
  }

  /** Save now (leaving the page, or "Try again" after an error). */
  flush(): Promise<void> {
    this.clear();
    if (this.state.status === "conflict") return Promise.resolve();
    if (this.inFlight) {
      this.again = true;
      return this.inFlight;
    }
    if (same(this.latest, this.saved)) return Promise.resolve();
    return this.send();
  }

  /** The document as the server now has it (opened, reloaded or restored): nothing to save. */
  rebase(doc: Saved): void {
    this.clear();
    this.again = false;
    this.saved = { title: doc.title, markdown: doc.markdown };
    this.latest = this.saved;
    this.expected = doc.updated;
    this.set({ status: "saved" });
  }

  /** After a conflict: save the person's words over the newer text. */
  keepMine(): Promise<void> {
    if (this.state.status !== "conflict" || !this.state.theirs) return Promise.resolve();
    this.expected = this.state.theirs;
    this.set({ status: "pending" });
    return this.send();
  }

  dispose(): void {
    this.clear();
  }

  private send(): Promise<void> {
    if (this.inFlight) {
      this.again = true;
      return this.inFlight;
    }
    if (this.state.status === "conflict") return Promise.resolve();
    const draft = this.latest;
    this.set({ status: "saving" });
    const run = this.options.save(draft, this.expected).then(
      (doc) => {
        this.inFlight = null;
        this.expected = doc.updated;
        this.saved = draft;
        if (this.again) {
          this.again = false;
          if (!same(this.latest, this.saved)) return this.send();
        }
        // A newer draft already has its own timer running.
        this.set({ status: same(this.latest, this.saved) ? "saved" : "pending" });
        return undefined;
      },
      (error: unknown) => {
        this.inFlight = null;
        this.again = false;
        const failure = this.options.failure(error);
        this.clear();
        this.set(
          failure.conflict
            ? { status: "conflict", theirs: failure.updated }
            : { status: "error", message: failure.message },
        );
      },
    );
    this.inFlight = run;
    return run;
  }

  private clear(): void {
    if (this.timer !== null) {
      clearTimeout(this.timer);
      this.timer = null;
    }
  }

  private set(state: SaveState): void {
    this.state = state;
    this.options.onState(state);
  }
}
