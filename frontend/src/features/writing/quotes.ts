/**
 * Quotations of the Quran or a hadith that differ from MIZAN's source. The server lists
 * them (`GET /writing/{id}/quotes`) and changes nothing; the person decides, per quotation,
 * whether to replace their words with the source's.
 */
import type { ExportFormat } from "./api";

export type AlteredQuote = {
  reference: string;
  /** The source's own text. */
  source: string;
  /** What the document gives. */
  given: string;
  lines: number[];
  status: string;
  changed: unknown[];
};

/** Only a Word or PDF file is a finished copy of the words; Markdown and HTML are the person's own text. */
export function needsChoice(format: ExportFormat, altered: AlteredQuote[]): boolean {
  return (format === "docx" || format === "pdf") && altered.length > 0;
}

/** The document with the given words of one quotation replaced by the source's. Nothing else changes. */
export function replaceWithSource(markdown: string, quote: AlteredQuote): string {
  const at = markdown.indexOf(quote.given);
  if (at < 0 || !quote.given) return markdown;
  return markdown.slice(0, at) + quote.source + markdown.slice(at + quote.given.length);
}
