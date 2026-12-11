/**
 * Settings → Connected apps: talk to your MIZAN from Telegram, Slack, email and WhatsApp.
 * For each app: whether this server runs it, whether your account is linked, the one-time
 * code that links it (and Unlink), and which of your agents answers you there
 * (`/api/bab/*`, docs/bab.md).
 */
import { useEffect, useState } from "react";
import type { ApiClient } from "../types";
import { useToast } from "../components/Toast";
import { Button } from "@/components/ui/button";
import { EmailLink } from "../components/EmailLink";
import { SlackLink } from "../components/SlackLink";
import { TelegramLink } from "../components/TelegramLink";
import { WhatsAppLink } from "../components/WhatsAppLink";
import { AgentSelect, useAgentChoices } from "../features/automation/AgentSelect";
import { APPS, answeredBy, appAgent, appAgents, type AppAgent, type AppChannel } from "../features/automation/apps";
import { detailMessage } from "../features/compare/logic";
import { ApiError } from "../hooks/useApi";

const LINKS: Record<AppChannel, (props: { api: ApiClient }) => React.ReactNode> = {
  telegram: TelegramLink,
  slack: SlackLink,
  email: EmailLink,
  whatsapp: WhatsAppLink,
};

export default function ConnectedAppsPage({ api }: { api: ApiClient }) {
  const { addToast } = useToast();
  const { agents, failed: agentsFailed } = useAgentChoices(api);
  const [views, setViews] = useState<Record<AppChannel, AppAgent> | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState<AppChannel | null>(null);

  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    api.get("/bab/agents").then(
      (data) => live && setViews(appAgents(data)),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [api, attempt]);

  const retry = () => {
    setFailed(false);
    setAttempt((n) => n + 1);
  };

  const choose = async (channel: AppChannel, name: string, agentId: string) => {
    setSaving(channel);
    try {
      const view = appAgent(await api.put(`/bab/agents/${channel}`, { agent_id: agentId || null }), channel);
      setViews((known) => (known ? { ...known, [channel]: view } : known));
      addToast({ type: "success", title: `Saved for ${name}`, description: answeredBy(view) });
    } catch (error) {
      const said = error instanceof ApiError ? (detailMessage(error.detail) ?? error.message) : (error as Error).message;
      addToast({ type: "error", title: `The agent for ${name} was not saved`, description: said || "Check your connection, then try again." });
    } finally {
      setSaving(null);
    }
  };

  return (
    <div className="page-wrapper">
      <div className="page-header">
        <div>
          <h2 className="page-title">Connected apps</h2>
          <p className="page-description">
            Talk to your MIZAN from the apps you already use. Link each one to your account with a one-time code
            (it works once, for 10 minutes), and choose which of your agents answers you there.
          </p>
        </div>
      </div>

      <div className="page-body space-y-6">
        {failed && (
          <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border bg-muted/40 p-3 text-sm text-muted-foreground" role="alert">
            <span>Which agent answers in each app could not be loaded. Check your connection, then try again.</span>
            <Button size="sm" variant="outline" onClick={retry}>
              Try again
            </Button>
          </div>
        )}
        {APPS.map(({ channel, name }) => {
          const Link = LINKS[channel];
          const view = views?.[channel];
          return (
            <section key={channel} aria-labelledby={`app-${channel}`} className="space-y-2">
              <h3 id={`app-${channel}`} className="text-sm font-semibold text-foreground">
                {name}
              </h3>
              <Link api={api} />
              <div className="rounded-lg border border-border bg-card p-3 space-y-1">
                {view ? (
                  <>
                    <AgentSelect
                      id={`app-agent-${channel}`}
                      label={`Agent that answers you in ${name}`}
                      value={view.agentId}
                      onChange={(agentId) => void choose(channel, name, agentId)}
                      agents={agents}
                      failed={agentsFailed}
                      disabled={saving === channel}
                    />
                    <p className="text-xs text-muted-foreground" aria-live="polite">
                      {saving === channel ? "Saving…" : answeredBy(view)}
                    </p>
                  </>
                ) : (
                  <p className="text-xs text-muted-foreground">
                    {failed ? "Your default agent answers here until this loads." : "Loading which agent answers here…"}
                  </p>
                )}
              </div>
            </section>
          );
        })}
      </div>
    </div>
  );
}
