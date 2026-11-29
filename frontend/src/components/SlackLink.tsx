/**
 * Bab Slack: link your own Slack account to your MIZAN.
 *
 * MIZAN gives a one-time code (10 minutes); sending "link <code>" to the MIZAN
 * app in a Slack direct message links it. A code shown in a channel stops
 * working. Then mention MIZAN in a thread: each message there runs as the
 * person who wrote it, and approvals come only to them.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import type { ApiClient } from "../types";
import { useToast } from "./Toast";

interface Status {
  available: boolean;
  workspace: string;
  linked: boolean;
  linked_user: string | null;
  linked_at: string | null;
  error: string;
}

export function SlackLink({ api }: { api: ApiClient }) {
  const { addToast } = useToast();
  const [code, setCode] = useState<{ text: string; expires: number } | null>(null);
  const { data: status, refetch } = useQuery({
    queryKey: ["bab", "slack"],
    queryFn: async () => (await api.get("/bab/slack")) as unknown as Status,
    retry: false,
  });
  const load = () => void refetch();

  if (!status) return null;
  if (!status.available)
    return (
      <div className="card p-4 text-sm text-muted-foreground">
        <div className="font-medium text-foreground">Slack</div>
        <p className="mt-1">
          Not running. An administrator saves the Slack app's bot token (SLACK_BOT_TOKEN) and app
          token (SLACK_APP_TOKEN) in System settings and restarts MIZAN.
          {status.error ? ` (${status.error})` : ""}
        </p>
      </div>
    );

  return (
    <div className="card p-4 space-y-2">
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="text-sm font-medium text-foreground">
            Slack{status.workspace ? ` · ${status.workspace}` : ""}
          </div>
          <p className="text-xs text-muted-foreground">
            {status.linked
              ? `Linked to Slack user ${status.linked_user ?? ""}: mention MIZAN in a thread to work there. Your messages run as you, approvals come only to you, and notices arrive in a direct message. Not you? Unlink now.`
              : "Work with your own MIZAN in Slack threads. Only linked people are answered, each as themselves."}
          </p>
        </div>
        {status.linked ? (
          <button
            className="btn-secondary btn-sm min-h-[36px]"
            onClick={async () => {
              await api.del("/bab/slack/link");
              setCode(null);
              load();
              addToast({ type: "success", title: "Slack unlinked" });
            }}
          >
            Unlink
          </button>
        ) : (
          <button
            className="btn-gold btn-sm min-h-[36px]"
            onClick={async () => {
              try {
                const made = await api.post("/bab/slack/link");
                setCode({ text: String(made.text), expires: Number(made.expires_in) });
              } catch (error) {
                addToast({ type: "error", title: "No code made", description: (error as Error).message });
              }
            }}
          >
            Link Slack
          </button>
        )}
      </div>
      {code && !status.linked && (
        <div className="text-xs space-y-1">
          <p className="text-foreground/75">Send this to the MIZAN app in a Slack direct message:</p>
          <code className="block font-mono break-all rounded bg-muted/50 p-2 select-all">{code.text}</code>
          <p className="text-muted-foreground">
            It works once, within {Math.round(code.expires / 60)} minutes. Never post it in a
            channel: a code seen there stops working. <button className="underline" onClick={load}>I sent it</button>
          </p>
        </div>
      )}
    </div>
  );
}
