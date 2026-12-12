import { FileText } from "lucide-react";
import type { ChatDocument } from "../types";

const KIND_WORDS: Record<string, string> = {
  pdf: "PDF",
  text: "Text",
  markdown: "Markdown",
  csv: "CSV",
};

/** The documents a person attached to a message. The message keeps only each
 *  document's id and name; the text the model read stays on the server. */
export function ChatDocuments({ documents }: { documents?: ChatDocument[] }) {
  if (!documents?.length) return null;
  return (
    <ul aria-label="Attached documents" className="mt-2 flex flex-wrap justify-end gap-2">
      {documents.map((doc, index) => (
        <li
          key={doc.id || `${doc.name}-${index}`}
          className="flex min-w-0 items-center gap-2 rounded-lg border border-border bg-card px-3 py-1.5 text-xs"
        >
          <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
          <span className="max-w-48 truncate font-medium" title={doc.name}>
            {doc.name}
          </span>
          {doc.kind && KIND_WORDS[doc.kind] && (
            <span className="text-muted-foreground">{KIND_WORDS[doc.kind]}</span>
          )}
        </li>
      ))}
    </ul>
  );
}
