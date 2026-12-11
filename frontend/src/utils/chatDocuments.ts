/**
 * Attachments of a chat message: images (Basar), audio, and documents MIZAN reads on its
 * server (Qira'ah: PDF, plain text, Markdown, CSV). The server decides what a document is
 * from its bytes; here the name and type only choose which files are offered and sent.
 */

export const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
export const AUDIO_TYPES = ["audio/mpeg", "audio/wav", "audio/webm"];
export const DOCUMENT_TYPES = ["application/pdf", "text/plain", "text/markdown", "text/x-markdown", "text/csv"];
export const DOCUMENT_EXTENSIONS = [".pdf", ".txt", ".md", ".markdown", ".csv"];
export const MAX_FILE_BYTES = 10 * 1024 ** 2;
export const MAX_IMAGES = 4;
export const MAX_DOCUMENTS = 4;
// The proxy in front of MIZAN takes 50 MB a request; base64 makes a file a third larger.
export const MAX_TOTAL_BYTES = 36 * 1024 ** 2;

const DOCUMENT_NAME = /\.(pdf|txt|md|markdown|csv)$/i;
const OFFICE_NAME = /\.(docx?|xlsx?|pptx?|odt|ods|odp)$/i;

export type AttachmentKind = "image" | "audio" | "document" | "office" | "unknown";

export function attachmentKind(file: File): AttachmentKind {
  if (IMAGE_TYPES.includes(file.type)) return "image";
  if (AUDIO_TYPES.includes(file.type)) return "audio";
  if (OFFICE_NAME.test(file.name)) return "office";
  if (DOCUMENT_TYPES.includes(file.type) || DOCUMENT_NAME.test(file.name)) return "document";
  return "unknown";
}

/** The files a message carries once ``added`` join ``previous``: audio alone; else up to
 * four images and four documents, within the size the server takes in one request. */
export function mergeAttachments(previous: File[], added: File[]): { files: File[]; notes: string[] } {
  const audio = added.filter((file) => attachmentKind(file) === "audio");
  if (audio.length) return { files: [audio[0]], notes: [] };
  const notes: string[] = [];
  const kept = previous.filter((file) => attachmentKind(file) !== "audio");
  let total = kept.reduce((sum, file) => sum + file.size, 0);
  const count = (kind: AttachmentKind) => kept.filter((file) => attachmentKind(file) === kind).length;
  for (const file of added) {
    const kind = attachmentKind(file);
    if (kind === "image" && count("image") >= MAX_IMAGES) {
      notes.push(`Up to ${MAX_IMAGES} images per message`);
      continue;
    }
    if (kind === "document" && count("document") >= MAX_DOCUMENTS) {
      notes.push(`Up to ${MAX_DOCUMENTS} documents per message`);
      continue;
    }
    if (total + file.size > MAX_TOTAL_BYTES) {
      notes.push(`Attachments go up to ${MAX_TOTAL_BYTES / 1024 ** 2} MB in all per message`);
      continue;
    }
    kept.push(file);
    total += file.size;
  }
  return { files: kept, notes: [...new Set(notes)] };
}
