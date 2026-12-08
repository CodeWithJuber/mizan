/**
 * llama.cpp, vLLM and LM Studio on the providers page: the address of a model server
 * the administrator runs, an optional key, and the models it serves now. MIZAN only
 * connects to the address given; it never starts a server (docs/cookbook.md).
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PasswordInput } from "../../components/PasswordInput";
import { addToast } from "../../components/Toast";
import { config } from "../../config";
import { authFetch } from "../../utils/authFetch";
import type { RuntimeSetting } from "../../utils/runtimeSettings";
import { LOCAL_RUNTIMES, isOn, runtimeChanges, runtimeSettings, type LocalRuntime } from "./runtimes";

type Failure = Error & { fields?: Record<string, string> };

async function settingsRequest(init?: RequestInit): Promise<RuntimeSetting[]> {
  const response = await authFetch(`${config.API_URL}/settings/runtime`, init);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = body.detail;
    const error: Failure = new Error(
      typeof detail === "string" ? detail : detail?.message ?? `The server answered ${response.status}`,
    );
    if (detail && typeof detail === "object" && detail.errors) error.fields = detail.errors;
    throw error;
  }
  return (body.settings ?? []) as RuntimeSetting[];
}

function LiveModels({ runtime, url }: { runtime: LocalRuntime; url: string }) {
  const models = useQuery({
    queryKey: ["local-runtime-models", runtime.name, url],
    queryFn: async (): Promise<{ id: string }[]> => {
      const response = await authFetch(`${config.API_URL}/providers/${runtime.name}/models?limit=50`);
      const body = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(`The server answered ${response.status}`);
      return Array.isArray(body.models) ? body.models : [];
    },
  });
  return (
    <div className="space-y-1" aria-live="polite">
      <div className="flex items-center gap-2">
        <p className="text-xs font-medium">Models it serves now</p>
        <Button
          variant="ghost"
          size="icon-xs"
          onClick={() => void models.refetch()}
          disabled={models.isFetching}
          aria-label={`Ask ${runtime.label} for its models again`}
        >
          <RefreshCw aria-hidden className={models.isFetching ? "motion-safe:animate-spin" : ""} />
        </Button>
      </div>
      {models.isLoading && <p className="text-xs text-muted-foreground">Asking {runtime.label}…</p>}
      {models.isError && (
        <p className="text-xs text-muted-foreground">
          The list could not be read: {models.error instanceof Error ? models.error.message : "network error"}.
        </p>
      )}
      {models.data && models.data.length === 0 && (
        <p className="text-xs text-muted-foreground">
          None listed: the server did not answer at this address, or has no model loaded. Start it with a model
          (<code className="code">{runtime.start}</code>), then ask again.
        </p>
      )}
      {models.data && models.data.length > 0 && (
        <ul className="flex flex-wrap gap-1">
          {models.data.map((model) => (
            <li key={model.id} className="code break-all">{model.id}</li>
          ))}
        </ul>
      )}
    </div>
  );
}

function RuntimeForm({ runtime, pair, onSaved }: {
  runtime: LocalRuntime;
  pair: { url: RuntimeSetting; key: RuntimeSetting };
  onSaved: (settings: RuntimeSetting[]) => void;
}) {
  const [url, setUrl] = useState(pair.url.value ?? "");
  const [key, setKey] = useState("");
  const [saving, setSaving] = useState(false);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const changes = runtimeChanges(pair, url, key);
  const urlId = `runtime-${runtime.name}-url`;
  const keyId = `runtime-${runtime.name}-key`;

  const save = async (values: Record<string, string | boolean | null>) => {
    setSaving(true);
    setErrors({});
    try {
      const settings = await settingsRequest({
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ values }),
      });
      setKey("");
      onSaved(settings);
      addToast({ type: "success", title: `${runtime.label} saved` });
    } catch (error) {
      const failure = error as Failure;
      setErrors(failure.fields ?? {});
      if (!failure.fields) addToast({ type: "error", title: `${runtime.label} not saved`, description: failure.message });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-3 rounded-lg border border-border p-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h4 className="font-medium">{runtime.label}</h4>
        <span className={`badge ${isOn(pair) ? "bg-success/12 text-foreground" : "bg-muted text-muted-foreground"}`}>
          {isOn(pair) ? "On" : "Off"}
        </span>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor={urlId}>Server address</Label>
          <Input
            id={urlId}
            value={url}
            onChange={(event) => setUrl(event.target.value)}
            placeholder={runtime.example}
            inputMode="url"
            autoComplete="off"
            aria-invalid={Boolean(errors[runtime.urlKey])}
            aria-describedby={errors[runtime.urlKey] ? `${urlId}-error` : undefined}
          />
          {errors[runtime.urlKey] && (
            <p id={`${urlId}-error`} className="text-xs text-destructive">{errors[runtime.urlKey]}</p>
          )}
          {pair.url.source === "environment" && (
            <p className="text-xs text-muted-foreground">From the server's .env; saving here overrides it.</p>
          )}
        </div>
        <div className="space-y-1">
          <Label htmlFor={keyId}>API key (optional)</Label>
          <PasswordInput
            id={keyId}
            value={key}
            onChange={setKey}
            placeholder={pair.key.is_set ? "Saved; type to replace" : "Only if the server requires one"}
            // Sized like the address field beside it (components/ui/input).
            className="h-8 w-full rounded-lg border border-input bg-transparent px-2.5 text-sm placeholder:text-muted-foreground focus-ring dark:bg-input/30"
            autoComplete="off"
          />
          {errors[runtime.keyKey] && <p className="text-xs text-destructive">{errors[runtime.keyKey]}</p>}
          {pair.key.is_set && pair.key.source === "admin" && (
            <button
              type="button"
              className="rounded-sm text-xs text-muted-foreground underline focus-ring"
              onClick={() => void save({ [runtime.keyKey]: null })}
              disabled={saving}
            >
              Remove the saved key
            </button>
          )}
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Button size="sm" onClick={() => void save(changes)} disabled={saving || Object.keys(changes).length === 0}>
          {saving ? "Saving…" : "Save"}
        </Button>
        <p className="text-xs text-muted-foreground">
          Empty address: off. Loopback and private addresses are allowed.
        </p>
      </div>
      {isOn(pair) && <LiveModels runtime={runtime} url={pair.url.value ?? ""} />}
    </div>
  );
}

export function LocalRuntimes({ onChange }: { onChange: () => void }) {
  const queryClient = useQueryClient();
  const settings = useQuery({ queryKey: ["runtime-settings"], queryFn: () => settingsRequest() });
  const saved = (next: RuntimeSetting[]) => {
    queryClient.setQueryData(["runtime-settings"], next);
    void queryClient.invalidateQueries({ queryKey: ["local-runtime-models"] });
    onChange();
  };
  const rows = LOCAL_RUNTIMES.flatMap((runtime) => {
    const pair = settings.data ? runtimeSettings(settings.data, runtime) : null;
    return pair ? [{ runtime, pair }] : [];
  });

  return (
    <section aria-labelledby="local-runtimes" className="card space-y-3 p-4">
      <div>
        <h3 id="local-runtimes" className="font-medium">Local model servers</h3>
        <p className="text-sm text-muted-foreground">
          llama.cpp, vLLM and LM Studio servers you run yourself. MIZAN connects to the address you give and never
          starts one; the <Link to="/settings/developer/cookbook" className="rounded-sm text-brand underline underline-offset-4 focus-ring">Cookbook</Link>{" "}
          shows which models fit this server.
        </p>
      </div>
      {settings.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {settings.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          The settings could not load: {settings.error instanceof Error ? settings.error.message : "network error"}.{" "}
          <button type="button" className="rounded-sm underline focus-ring" onClick={() => void settings.refetch()}>
            Try again
          </button>
        </p>
      )}
      {settings.data && rows.length === 0 && (
        <p className="text-sm text-muted-foreground">This server's version has no local model settings.</p>
      )}
      {rows.map(({ runtime, pair }) => (
        // Keyed by the saved address, so the form starts again from what the server keeps.
        <RuntimeForm key={`${runtime.name}:${pair.url.value ?? ""}`} runtime={runtime} pair={pair} onSaved={saved} />
      ))}
    </section>
  );
}
