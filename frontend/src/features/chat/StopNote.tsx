/**
 * How a stopped or interrupted run left things: what it had already changed, what it did
 * outside the project's files, what was still going when it ended, and Rewind. "Nothing
 * was changed" only when every step only read.
 */
import { History } from "lucide-react";
import { Button } from "@/components/ui/button";
import type { ChatMessage as ChatMessageType } from "../../types";
import { changesMade, sideEffects } from "./runOutcome";

export function StopNote({ msg, rewindPoint, onRewind }: {
  msg: ChatMessageType;
  rewindPoint?: NonNullable<ChatMessageType["checkpoint"]>;
  onRewind?: (checkpoint: NonNullable<ChatMessageType["checkpoint"]>) => void;
}) {
  const { files, commands } = changesMade(msg.activity);
  const { outside, unfinishedCommands, unfinished, failed, rewindable, onlyRead } = sideEffects(msg.activity);
  const ran = commands ? `run ${commands} command${commands === 1 ? "" : "s"}` : "";
  const ended = msg.stopped ? "when you stopped" : "when the run was interrupted";
  return (
    <div role="status" className="mt-2 space-y-1 text-sm text-muted-foreground">
      <p>
        {msg.stopped
          ? `Stopped by you · ${msg.content.length ? "received text kept" : "no answer received"}`
          : `Interrupted · ${msg.content.trim() ? "partial response saved" : "no answer received"}`}
      </p>
      {files.length > 0 ? (
        <p>
          It had already changed <span className="font-medium text-foreground">{files.join(", ")}</span>
          {ran ? ` and ${ran}` : ""}.
        </p>
      ) : ran ? (
        <p>It had already {ran}.</p>
      ) : null}
      {unfinishedCommands > 0 && (
        <p className="text-foreground">
          {unfinishedCommands === 1
            ? `A command was still running ${ended}; it may have partly run.`
            : `${unfinishedCommands} commands were still running ${ended}; they may have partly run.`}
        </p>
      )}
      {unfinished.length > 0 && (
        <p className="text-foreground">
          {`Still going ${ended}, so it may have partly happened: ${unfinished.join("; ")}.`}
        </p>
      )}
      {outside.length > 0 && (
        <p>
          Done outside the project's files, which Rewind cannot undo:{" "}
          <span className="font-medium text-foreground">{outside.join("; ")}</span>.
        </p>
      )}
      {failed.length > 0 && (
        <p>{`Failed, but may have done part of its work: ${failed.join("; ")}.`}</p>
      )}
      {onlyRead && <p>Nothing was changed.</p>}
      {(files.length > 0 || commands > 0 || rewindable) && rewindPoint && onRewind && (
        <Button size="sm" variant="outline" onClick={() => onRewind(rewindPoint)}>
          <History /> Rewind these changes
        </Button>
      )}
    </div>
  );
}
