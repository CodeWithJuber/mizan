import { useEffect, useState } from "react";
import { FileText, Music, X } from "lucide-react";
import { attachmentKind } from "../utils/chatDocuments";

function Attachment({ file, onRemove }: { file: File; onRemove: () => void }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    const objectUrl = URL.createObjectURL(file);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [file]);
  return (
    <div className="flex items-center gap-3 p-2 rounded-xl border border-border bg-muted/50 min-w-0">
      {file.type.startsWith("image/") && url ? (
        <a
          href={url}
          target="_blank"
          rel="noopener noreferrer"
          aria-label={`View ${file.name}`}
        >
          <img
            src={url}
            alt={file.name}
            className="h-16 w-16 object-cover rounded-lg"
          />
        </a>
      ) : attachmentKind(file) === "audio" ? (
        <Music className="size-6 text-muted-foreground" aria-hidden="true" />
      ) : (
        <FileText className="size-6 text-muted-foreground" aria-hidden="true" />
      )}
      <div className="min-w-0">
        <p className="text-xs font-medium truncate max-w-40">{file.name}</p>
        <p className="text-xs text-muted-foreground">
          {(file.size / 1024 ** 2).toFixed(1)} MB
        </p>
      </div>
      <button
        type="button"
        onClick={onRemove}
        aria-label={`Remove ${file.name}`}
        className="p-2 ml-auto rounded-lg text-muted-foreground hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
      >
        <X className="size-4" aria-hidden="true" />
      </button>
    </div>
  );
}
export function ChatAttachments({
  files,
  onRemove,
}: {
  files: File[];
  onRemove: (index: number) => void;
}) {
  return (
    <div className="flex flex-wrap gap-2 pb-3">
      {files.map((file, index) => (
        <Attachment
          key={`${file.name}-${file.lastModified}-${index}`}
          file={file}
          onRemove={() => onRemove(index)}
        />
      ))}
    </div>
  );
}
