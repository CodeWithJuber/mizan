/**
 * Finished files (docs/files.md): what a file MIZAN made is, in plain words, and
 * its download. `GET /api/files/{id}` says what it is; `GET /api/files/{id}/download`
 * gives its bytes, only to its owner, so they are fetched with the person's own
 * credentials and saved under the name the server gives.
 */
import { config } from "../../config";
import { apiErrorMessage } from "../../hooks/useApi";
import { authFetch } from "../../utils/authFetch";

export interface FileInfo {
  id: string;
  title: string;
  kind: "file";
  /** What was made: "slides", "spreadsheet" or "image". */
  format: string;
  session_id: string;
  created_at: string;
  content_type: string;
  size: number;
  /** The download name of the file's own form. */
  filename: string;
  /** The forms it can be downloaded in, its own first. */
  forms: string[];
  sizes: Record<string, number>;
}

const FORMATS: Record<string, string> = {
  slides: "Slide deck",
  spreadsheet: "Spreadsheet",
  image: "Image",
};

const FORMS: Record<string, string> = {
  pptx: "PowerPoint (.pptx)",
  html: "Web page (.html)",
  xlsx: "Excel (.xlsx)",
  jpg: "JPEG image (.jpg)",
  png: "PNG image (.png)",
};

export function formLabel(form: string): string {
  return FORMS[form] ?? `.${form}`;
}

export function readableSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function describeFile(file: FileInfo): string {
  return `${FORMATS[file.format] ?? "File"} · ${readableSize(file.size)}`;
}

/** The UTF-8 name from Content-Disposition (`filename*=`), else the plain one, else
 *  the fallback; only its last part, so a name can never be a path. */
export function downloadName(disposition: string | null, fallback: string): string {
  let name = "";
  const encoded = disposition?.match(/filename\*=UTF-8''([^;]+)/i)?.[1];
  if (encoded) {
    try {
      name = decodeURIComponent(encoded);
    } catch {
      name = "";
    }
  }
  if (!name) name = disposition?.match(/filename="([^"]+)"/i)?.[1] ?? "";
  const last = name.split(/[\\/]/).pop()?.trim() ?? "";
  return last && last !== "." && last !== ".." ? last : fallback;
}

/** What a file is, or null when the id is not one of the person's files. */
export async function fetchFile(id: string): Promise<FileInfo | null> {
  const response = await authFetch(`${config.API_URL}/files/${encodeURIComponent(id)}`);
  if (response.status === 404) return null;
  if (!response.ok) throw new Error(`Could not read the file (${response.status}).`);
  const body = (await response.json()) as { file?: FileInfo };
  return body.file ?? null;
}

/** Download one form of the file under the server's name. */
export async function downloadFile(file: FileInfo, form: string): Promise<void> {
  const response = await authFetch(
    `${config.API_URL}/files/${encodeURIComponent(file.id)}/download?form=${encodeURIComponent(form)}`,
  );
  if (!response.ok) {
    const body = (await response.json().catch(() => ({}))) as Record<string, unknown>;
    const detail = body.detail;
    const message =
      detail && typeof detail === "object" && typeof (detail as { message?: unknown }).message === "string"
        ? (detail as { message: string }).message
        : apiErrorMessage(body);
    throw new Error(message || `The download failed (${response.status}).`);
  }
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = downloadName(response.headers.get("Content-Disposition"), `${file.title}.${form}`);
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
