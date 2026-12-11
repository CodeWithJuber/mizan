/** Cards under an answer for the artifacts saved with it: a finished file MIZAN made
 *  (docs/files.md) shows its downloads; any other artifact opens the panel. */
import { useQuery } from "@tanstack/react-query";
import { FileCode } from "lucide-react";
import { Button } from "@/components/ui/button";
import { FileCard } from "../files/FileCard";
import { fetchFile } from "../files/fileForms";
import { useChatActions, useChatState } from "./ChatProvider";

// Kinds the panel shows; anything else may be a finished file, which says so itself.
const PANEL_KINDS = new Set(["code", "html", "image"]);

function OpenArtifact({ title }: { title: string }) {
  const { setShowArtifacts } = useChatActions();
  return (
    <Button variant="outline" size="sm" onClick={() => setShowArtifacts(true)}>
      <FileCode aria-hidden="true" />
      <span className="max-w-48 truncate">{title}</span>
      <span className="text-muted-foreground">· Open</span>
    </Button>
  );
}

function FileOrArtifact({ id, title }: { id: string; title: string }) {
  // A file never changes once made: read what it is once.
  const file = useQuery({ queryKey: ["file", id], queryFn: () => fetchFile(id), staleTime: Infinity });
  if (file.data) return <FileCard file={file.data} />;
  return <OpenArtifact title={title} />;
}

export function MessageArtifacts({ ids }: { ids?: string[] }) {
  const { artifacts } = useChatState();
  if (!ids?.length) return null;
  return (
    <div className="mt-2 flex flex-wrap gap-2">
      {ids.map((id) => {
        const artifact = artifacts.find((item) => item.id === id);
        const title = artifact?.title ?? "Artifact";
        return artifact && PANEL_KINDS.has(artifact.kind) ? (
          <OpenArtifact key={id} title={title} />
        ) : (
          <FileOrArtifact key={id} id={id} title={title} />
        );
      })}
    </div>
  );
}
