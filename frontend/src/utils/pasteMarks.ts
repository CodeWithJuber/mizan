/**
 * What the composer saw the person paste, so the server can tell typed words from pasted
 * ones (backend/security/composed.py, docs/amanah.md#what-counts-as-the-persons-own-words).
 *
 * `marksFor` gives the pasted spans of a message the composer can vouch for, possibly none
 * ("every word was typed"), or `undefined` when it cannot: text put in by the app (a recovered
 * draft, a voice transcript, a starter prompt), a replaced or half-edited paste, an input
 * event it does not know. The server then treats a long message as outside text. A paste that
 * is only one address counts as typed: the person is giving MIZAN that address.
 */

export const MAX_PASTES = 50;
export const MAX_PASTE_LENGTH = 200_000;

const ONLY_AN_ADDRESS = /^\s*https?:\/\/\S+\s*$/i;
// Input types that put in words the person typed (or took out), never words from elsewhere.
const TYPED_INPUT = /^(insertText|insertLineBreak|insertParagraph|insertCompositionText|insertFromComposition|delete.*|history.*|format.*)$/;
const WINDOW = 24;

export class PasteTracker {
  private pasted: string[] = [];
  private known = "";
  private tainted = false;

  /** The person pasted or dropped these words into the box. */
  paste(text: string) {
    if (!text) return;
    if (ONLY_AN_ADDRESS.test(text)) return;
    if (this.pasted.length >= MAX_PASTES || text.length > MAX_PASTE_LENGTH) {
      this.tainted = true;
      return;
    }
    this.pasted.push(text);
  }

  /** The person changed the box: `before` is what it held, `after` what it holds now. */
  edited(before: string, after: string) {
    // The box held words nobody typed here since the last edit (the app set them).
    if (before !== this.known) this.tainted = true;
    this.known = after;
  }

  /** The browser says what kind of input is about to happen. */
  input(inputType: string) {
    if (inputType === "insertFromPaste" || inputType === "insertFromDrop") return;
    if (!TYPED_INPUT.test(inputType)) this.tainted = true;
  }

  reset() {
    this.pasted = [];
    this.known = "";
    this.tainted = false;
  }

  marksFor(content: string): string[] | undefined {
    if (this.tainted || content.trim() !== this.known.trim()) return undefined;
    const kept: string[] = [];
    for (const span of this.pasted) {
      if (content.includes(span)) {
        kept.push(span);
        continue;
      }
      // Gone from the message: fine. Half there (edited): the rest cannot be vouched for.
      for (let i = 0; i < span.length; i += WINDOW) {
        const piece = span.slice(i, i + WINDOW);
        if (piece.trim().length >= 8 && content.includes(piece)) return undefined;
      }
    }
    return [...new Set(kept)];
  }
}

/** The one composer's tracker. */
export const pasteTracker = new PasteTracker();
