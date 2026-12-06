/** A failed answer as a regression task of the AGI test (Ibrah, `POST /api/imtihan/ibrah`). */

export type FailureKind = "complaint" | "sidq" | "check";

export const FAILURE_KINDS: { kind: FailureKind; title: string; hint: string }[] = [
  { kind: "complaint", title: "Someone said it was wrong", hint: "a correction or complaint about this answer" },
  { kind: "sidq", title: "The Truth Gate corrected it", hint: "a wrong sum or quote MIZAN replaced or removed" },
  { kind: "check", title: "A check failed", hint: "a result MIZAN could not verify, or a test it did not pass" },
];

const MAX_WORDS = 10;

/** Rule words as typed: split by commas or lines, trimmed, without blanks or repeats. */
export function ruleWords(text: string): string[] {
  const seen = new Set<string>();
  for (const part of text.split(/[,\n]/)) {
    const word = part.trim().replace(/\s+/g, " ");
    if (word) seen.add(word);
  }
  return [...seen].slice(0, MAX_WORDS);
}

export interface RegressionForm {
  sessionId: string;
  messageId: string;
  kind: FailureKind;
  expected: string;
  sayAny: string;
  sayNone: string;
  /** A Quran (surah:ayah) or hadith (collection number) reference, scored against the source. */
  reference: string;
}

export function regressionBody(form: RegressionForm) {
  const reference = form.reference.trim();
  return {
    session_id: form.sessionId,
    message_id: form.messageId,
    kind: form.kind,
    expected: form.expected.trim(),
    say_any: ruleWords(form.sayAny),
    say_none: ruleWords(form.sayNone),
    ...(reference ? { source: /^\d{1,3}\s*:\s*\d/.test(reference) ? "quran" : "hadith", reference } : {}),
  };
}
