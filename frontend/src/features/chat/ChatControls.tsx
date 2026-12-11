/**
 * Chat controls under the thread: what the person allowed "always" in this chat (each
 * can be taken back), and the choices that carry out a plan MIZAN proposed in plan mode.
 */
import { useEffect } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCheck, Play } from "lucide-react";
import { Button } from "@/components/ui/button";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import { addToast } from "../../components/Toast";
import { allowedLabel, type PermissionMode } from "../../utils/agentActivity";
import { PERMISSION_LABELS } from "../../components/PermissionModeSwitch";
import { useChatActions, useChatState } from "./ChatProvider";

interface Allowed {
  tool: string;
  created?: string;
}

const alwaysKey = (sessionId: string) => ["chat-always", sessionId] as const;

/** The chat's "always" grants; refreshed when the person answers a prompt with Always. */
export function useAllowedAlways() {
  const { sessionId, activity } = useChatState();
  const queryClient = useQueryClient();
  const granted = activity.approvals.filter((approval) => approval.decision === "always").length;
  const query = useQuery({
    queryKey: alwaysKey(sessionId),
    enabled: Boolean(sessionId),
    staleTime: 30_000,
    retry: false,
    queryFn: async () => {
      const response = await authFetch(`${config.API_URL}/chat/${encodeURIComponent(sessionId)}/always`);
      if (!response.ok) return [] as Allowed[];
      const body = await response.json().catch(() => ({}));
      return (Array.isArray(body.always) ? body.always : []) as Allowed[];
    },
  });
  useEffect(() => {
    if (granted) void queryClient.invalidateQueries({ queryKey: alwaysKey(sessionId) });
  }, [granted, queryClient, sessionId]);

  const revoke = async (key: string) => {
    const response = await authFetch(
      `${config.API_URL}/chat/${encodeURIComponent(sessionId)}/always/${encodeURIComponent(key)}`,
      { method: "DELETE" },
    );
    if (!response.ok && response.status !== 404) {
      addToast({ type: "error", title: "Could not take it back", description: `The server answered ${response.status}.` });
      return;
    }
    queryClient.setQueryData<Allowed[]>(alwaysKey(sessionId), (items = []) => items.filter((item) => item.tool !== key));
    addToast({ type: "info", title: `MIZAN asks again before: ${allowedLabel(key)}` });
  };
  return { allowed: query.data ?? [], revoke };
}

/** What approving a plan lets the run do, each naming the mode it sets for this chat. */
const PLAN_CHOICES: { mode: PermissionMode; label: string; primary?: boolean }[] = [
  { mode: "auto_edits", label: "Approve and auto-accept edits", primary: true },
  { mode: "ask", label: "Approve and ask before each change" },
];

/**
 * After an answer given in Plan mode (in a project chat or not): carry it out with
 * edits accepted, carry it out asking before each change, or keep planning. Each
 * choice names the mode it sets; leaving Plan mode is for this chat only. The server
 * is told by the button, never by the words, that the plan was approved.
 */
export function PlanApproval() {
  const { messages, streaming } = useChatState();
  const actions = useChatActions();
  const last = messages[messages.length - 1];
  const asked = [...messages].reverse().find((message) => message.role === "user");
  if (streaming || !last || last.role !== "assistant" || last.error || last.stopped || asked?.mode !== "plan") {
    return null;
  }
  const run = (mode: PermissionMode) => {
    // The next chats keep the person's own default: this is for this chat only.
    actions.setPermissionMode(mode, { remember: false });
    void actions.sendMessage("Run the approved plan", { planApproved: true, permissionMode: mode });
  };
  return (
    <section aria-label="Approve the plan" className="mb-2 rounded-xl border bg-card px-3 py-2 text-sm">
      <p className="flex items-start gap-2 text-muted-foreground">
        <CheckCheck className="mt-0.5 size-4 shrink-0 text-brand" aria-hidden />
        <span>This is a plan, and nothing was changed for it. How should MIZAN carry it out?</span>
      </p>
      <div className="mt-2 flex flex-wrap gap-2">
        {PLAN_CHOICES.map((choice) => (
          <Button key={choice.mode} size="sm" variant={choice.primary ? "default" : "outline"} onClick={() => run(choice.mode)}>
            {choice.primary && <Play aria-hidden />}
            {choice.label}
            <span className="font-normal opacity-80">· {PERMISSION_LABELS[choice.mode].title}</span>
          </Button>
        ))}
        <Button size="sm" variant="ghost" onClick={actions.focusComposer}>
          Keep planning <span className="font-normal text-muted-foreground">· {PERMISSION_LABELS.plan.title}</span>
        </Button>
      </div>
    </section>
  );
}
