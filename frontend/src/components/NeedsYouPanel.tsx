/**
 * Needs you: everything waiting on the user in one bundle — pending
 * approvals, cap alerts, blocked runs, unverified claims — instead of
 * drip-feed alerts (ADHD-first external structure, Lane B gap 6).
 * Uncertainty is shown as tag counts, never a confidence percentage.
 */

import { useCallback, useEffect, useState } from "react";
import type { ApiClient } from "../types";

interface NeedsYou {
  needs_you: boolean;
  pending_approvals: { run_id: string; tool: string; reason?: string }[];
  cap_alerts: { window: string; alert: string; cap_usd: number; spent_usd: number }[];
  blocked_runs: { run_id: string; reason: string }[];
  unverified_claims: { claim_id: string; text: string }[];
  uncertainty: {
    counts: Record<string, number>;
    total: number;
    state: string;
    what_would_change_my_mind: { claim_text: string; needed: string }[];
  };
}

function isNeedsYou(data: unknown): data is NeedsYou {
  return (
    typeof data === "object" &&
    data !== null &&
    "needs_you" in data &&
    "pending_approvals" in data
  );
}

export default function NeedsYouPanel({ api }: { api: ApiClient }) {
  const [data, setData] = useState<NeedsYou | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const result = await api.get("/needs-you");
      if (isNeedsYou(result)) {
        setData(result);
        setLoadError(false);
      } else {
        setLoadError(true);
      }
    } catch {
      setLoadError(true);
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => {
    load();
  }, [load]);

  if (loading) {
    return (
      <section aria-busy="true" className="space-y-2">
        <h2 className="text-base font-semibold">Needs you</h2>
        <p className="text-sm text-muted-foreground">Checking what is waiting on you…</p>
      </section>
    );
  }
  if (loadError || !data) {
    return (
      <section className="space-y-2">
        <h2 className="text-base font-semibold">Needs you</h2>
        <p className="text-sm text-muted-foreground">
          Could not load what is waiting on you. Nothing was hidden on purpose — try again.
        </p>
        <button type="button" onClick={load} className="btn-secondary">
          Try again
        </button>
      </section>
    );
  }

  const counts = data.uncertainty.counts;
  return (
    <section className="space-y-3">
      <h2 className="text-base font-semibold">Needs you</h2>
      {!data.needs_you && (
        <p className="text-sm text-muted-foreground">
          Nothing needs you right now. Next step: start a chat or a verification run.
        </p>
      )}
      {data.pending_approvals.map((approval) => (
        <p key={`${approval.run_id}-${approval.tool}`} className="text-sm">
          Approval waiting: <strong>{approval.tool}</strong>
          {approval.reason ? ` — ${approval.reason}` : ""}
        </p>
      ))}
      {data.cap_alerts.map((alert) => (
        <p key={alert.window} className="text-sm">
          Cost alert: {alert.window} cap at ${alert.spent_usd.toFixed(2)} of $
          {alert.cap_usd.toFixed(2)} (estimate, alert-only unless you set a hard cap).
        </p>
      ))}
      {data.blocked_runs.map((run) => (
        <p key={run.run_id} className="text-sm text-muted-foreground">
          Blocked run {run.run_id}: {run.reason}.
        </p>
      ))}
      {data.unverified_claims.map((claim) => (
        <p key={claim.claim_id} className="text-sm">
          Could not verify yet: <span dir="auto">{claim.text}</span>
        </p>
      ))}
      {data.uncertainty.total > 0 && (
        <p className="text-sm text-muted-foreground">
          Claims so far: {counts.verified ?? 0} verified · {counts["from-earlier"] ?? 0}{" "}
          from-earlier · {counts["could-not-verify"] ?? 0} could-not-verify ·{" "}
          {counts.contested ?? 0} contested.
        </p>
      )}
      {data.uncertainty.what_would_change_my_mind.map((changer) => (
        <p key={changer.claim_text} className="text-sm text-muted-foreground">
          What would change my mind on “<span dir="auto">{changer.claim_text}</span>”:{" "}
          {changer.needed}.
        </p>
      ))}
    </section>
  );
}
