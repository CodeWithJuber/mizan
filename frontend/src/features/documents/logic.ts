/**
 * Documents (docs/documents.md): the shapes the server returns, and the pure helpers the
 * page uses to show an invoice's fields beside the checks MIZAN ran on them and to edit
 * a value without touching the quote it was read from.
 */

export type Status = "received" | "extracting" | "validated" | "needs_review" | "failed";

export interface Field {
  value: unknown;
  quote: string;
}

export type Line = Partial<Record<LineField, Field>>;

export interface Fields {
  vendor?: Field;
  invoice_number?: Field;
  date?: Field;
  currency?: Field;
  subtotal?: Field;
  tax?: Field;
  total?: Field;
  lines?: Line[];
}

export interface Check {
  check: string;
  field: string | null;
  ok: boolean;
  detail?: string;
}

export interface Doc {
  id: string;
  name: string;
  kind: "pdf" | "image" | "csv" | "text";
  media_type: string;
  size: number;
  status: Status;
  error: string | null;
  text_source: "document" | "model" | null;
  fields: Fields | null;
  checks: Check[];
  reviewed_by: string | null;
  created: number;
  updated: number;
  text?: string;
  duplicate?: boolean;
}

export const TOP_FIELDS = ["vendor", "invoice_number", "date", "currency", "subtotal", "tax", "total"] as const;
export type TopField = (typeof TOP_FIELDS)[number];
export const LINE_FIELDS = ["description", "quantity", "unit_price", "amount"] as const;
export type LineField = (typeof LINE_FIELDS)[number];

export const ACCEPT = ".pdf,.png,.jpg,.jpeg,.webp,.gif,.csv,.txt";

const LABELS: Record<string, string> = {
  vendor: "Vendor",
  invoice_number: "Invoice number",
  date: "Date",
  currency: "Currency",
  subtotal: "Subtotal",
  tax: "Tax",
  total: "Total",
  description: "Description",
  quantity: "Quantity",
  unit_price: "Unit price",
  amount: "Amount",
};

export function label(name: string): string {
  return LABELS[name] ?? name;
}

/** What the status means to the person, never colour alone. */
export function statusWords(doc: Pick<Doc, "status" | "reviewed_by">): string {
  switch (doc.status) {
    case "received":
      return "Waiting to be read";
    case "extracting":
      return "Reading";
    case "validated":
      return doc.reviewed_by ? "Confirmed by you" : "Every check passed";
    case "needs_review":
      return "Needs your review";
    case "failed":
      return "Could not be read";
  }
}

/** Filled for what needs the person, tinted for success and failure, plain otherwise. */
export function statusTone(status: Status): string {
  switch (status) {
    case "needs_review":
      return "bg-primary text-primary-foreground";
    case "failed":
      // The tint carries the meaning; red text on a red tint is under 4.5:1 on the light page.
      return "bg-destructive/10 text-foreground";
    case "validated":
      return "bg-success/10 text-foreground";
    default:
      return "bg-muted text-muted-foreground";
  }
}

/** A document still being worked on: the page asks again until it settles. */
export function busy(status: Status | undefined): boolean {
  return status === "received" || status === "extracting";
}

export function shown(value: unknown): string {
  if (value === null || value === undefined) return "";
  return typeof value === "object" ? JSON.stringify(value) : String(value);
}

/** The checks about one field: the server names a line's field "line 2 amount". */
export function checksFor(checks: Check[], field: string): Check[] {
  return checks.filter((check) => check.field === field);
}

/** The checks about no single field (the document as a whole). */
export function generalChecks(checks: Check[], fields: Fields | null): Check[] {
  const named = new Set<string>(TOP_FIELDS);
  (fields?.lines ?? []).forEach((_, index) => LINE_FIELDS.forEach((name) => named.add(`line ${index + 1} ${name}`)));
  return checks.filter((check) => !check.field || !named.has(check.field));
}

/**
 * The fields with one value changed (a copy). A value the person clears, on a field the
 * document gave no quote for, is removed rather than kept as an empty field.
 */
export function withValue(fields: Fields, field: TopField | [number, LineField], value: string): Fields {
  const next: Fields = { ...fields, lines: fields.lines?.map((line) => ({ ...line })) };
  if (Array.isArray(field)) {
    const [index, name] = field;
    const line = next.lines?.[index];
    if (!line) return fields;
    const old = line[name];
    if (value === "" && !old?.quote) delete line[name];
    else line[name] = { quote: old?.quote ?? "", value };
    return next;
  }
  const old = next[field];
  if (value === "" && !old?.quote) delete next[field];
  else next[field] = { quote: old?.quote ?? "", value };
  if (!next.lines) delete next.lines;
  return next;
}

export function failedCount(checks: Check[]): number {
  return checks.filter((check) => !check.ok).length;
}

export function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}
