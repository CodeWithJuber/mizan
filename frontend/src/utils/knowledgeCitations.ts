/** Passages of your own files (My knowledge) that the model was shown for an answer. */

export interface KnowledgeLine {
  id: string;
  file: string;
  file_id: string;
  scope: string;
  page: number | null;
  passage: string;
}

const record = (value: unknown): value is Record<string, unknown> =>
  typeof value === "object" && value !== null && !Array.isArray(value);

export function knowledgeLines(value: unknown): KnowledgeLine[] {
  if (!Array.isArray(value)) return [];
  return value.flatMap((item) =>
    record(item) && typeof item.file === "string" && item.file.trim() && typeof item.passage === "string"
      ? [{
          id: typeof item.id === "string" ? item.id : "",
          file: item.file,
          file_id: typeof item.file_id === "string" ? item.file_id : "",
          scope: typeof item.scope === "string" ? item.scope : "",
          page: typeof item.page === "number" && Number.isFinite(item.page) ? item.page : null,
          passage: item.passage,
        }]
      : [],
  );
}

export function knowledgeHeadline(lines: KnowledgeLine[]): string {
  const files = new Set(lines.map((line) => line.file));
  const what = lines.length === 1 ? "1 passage" : `${lines.length} passages`;
  if (files.size === 1) return `Used ${what} from your file ${[...files][0]}`;
  return `Used ${what} from ${files.size} of your files`;
}
