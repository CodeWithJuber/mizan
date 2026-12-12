/**
 * Files (/library/files): what the person's agents made (artifacts, with versions) and
 * the documents they saved (Writing), from `GET /api/files`. Pure helpers for the page.
 */
import type { ArtifactKind } from "../../types";
import { artifactDownloadName } from "../../utils/artifacts";

export interface FileItem {
  kind: "artifact" | "document";
  id: string;
  title: string;
  /** An artifact's kind (code, html, markdown, image); a saved document is markdown. */
  type: string;
  language?: string | null;
  version?: number | null;
  chat_id?: string | null;
  chat_open?: boolean;
  updated: string;
}

export interface FilesPage {
  files: FileItem[];
  limit: number;
  offset: number;
  next_offset: number | null;
  documents_unavailable?: boolean;
}

const KINDS: ArtifactKind[] = ["code", "html", "markdown", "image"];

/** How a file is previewed; a kind this page does not know is shown as text, never run. */
export function previewKind(item: FileItem): ArtifactKind {
  if (item.kind === "document") return "markdown";
  return (KINDS as string[]).includes(item.type) ? (item.type as ArtifactKind) : "code";
}

export function typeWord(item: FileItem): string {
  if (item.kind === "document") return "Saved document";
  if (item.type === "html") return "Web page";
  if (item.type === "markdown") return "Markdown";
  if (item.type === "image") return "Image";
  return item.language ? `Code (${item.language})` : "Code";
}

export function downloadName(item: FileItem, content: string): string {
  if (item.kind === "document") {
    return `${item.title.replace(/[^a-zA-Z0-9_.-]/g, "_") || "document"}.md`;
  }
  return artifactDownloadName(
    {
      id: item.id,
      session_id: item.chat_id ?? "",
      title: item.title,
      kind: previewKind(item),
      language: item.language ?? undefined,
      versions: [],
    },
    content,
  );
}
