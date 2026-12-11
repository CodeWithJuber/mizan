/**
 * Pick the model for the next message: the models of the providers configured
 * on this server, by name, provider and price (GET /api/models, from the
 * providers' live lists). The server refuses a model that is unknown or whose
 * provider has no key, so only what is listed here can be sent.
 */
import { useId, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { useApi } from "../../hooks/useApi";
import { useAuth } from "../../app/auth";
import { matches } from "../connectors/catalogue";
import { groupByProvider, normalizeModels, priceText, type ModelChoice } from "./logic";

export function useModelChoices() {
  const api = useApi();
  const { token } = useAuth();
  return useQuery({
    queryKey: ["model-choices"],
    enabled: Boolean(token),
    staleTime: 5 * 60_000,
    queryFn: async () => normalizeModels(await api.get("/models?limit=200")),
  });
}

export interface ModelPickerProps {
  /** The chosen model id; empty = the agent's own model. */
  value: string;
  onChange: (id: string) => void;
  /** The model a message runs with when none is chosen (the project's or agent's), named on the empty choice. */
  ownModel?: string;
  idPrefix?: string;
}

/** The "agent's own model" choice: a radio group cannot hold an empty value. */
const OWN = "\u0000own";

function Option({ value, title, detail, id }: { value: string; title: string; detail?: string; id?: string }) {
  const labelId = useId();
  return (
    <label className="flex min-h-9 w-full cursor-pointer items-start gap-2 rounded-md px-2 py-1.5 hover:bg-muted has-[[data-checked]]:bg-accent">
      <RadioGroupItem value={value} aria-labelledby={labelId} className="mt-0.5" />
      <span id={labelId} className="min-w-0 flex-1">
        <span className="block truncate text-sm font-medium">{title}</span>
        {detail && <span className="block text-xs text-muted-foreground">{detail}</span>}
        {id && id !== title && <span className="block truncate font-mono text-xs text-muted-foreground">{id}</span>}
      </span>
    </label>
  );
}

export function ModelPicker({ value, onChange, ownModel, idPrefix = "model-picker" }: ModelPickerProps) {
  const [query, setQuery] = useState("");
  const { data, isLoading, error, refetch } = useModelChoices();
  const models = data?.models ?? [];
  const shown = models.filter((model: ModelChoice) => matches(query, [model.name, model.id, model.provider_name, model.provider]));
  // A model typed or saved earlier that the list does not hold is still shown as chosen.
  const unlisted = value && !models.some((model) => model.id === value) ? value : "";

  return (
    <div className="space-y-2">
      <p id={`${idPrefix}-label`} className="text-xs font-medium text-muted-foreground">Model for the next message</p>
      <Input id={`${idPrefix}-search`} aria-label="Search models" placeholder="Search models" value={query}
        onChange={(event) => setQuery(event.target.value)} className="h-8" />
      <RadioGroup aria-labelledby={`${idPrefix}-label`} value={value || OWN}
        onValueChange={(next) => onChange(next === OWN ? "" : String(next))}
        className="max-h-72 gap-0.5 overflow-y-auto">
        <Option value={OWN} title={ownModel ? `Default (${ownModel})` : "Agent's own model"} />
        {unlisted && <Option value={unlisted} title={unlisted} detail="Not in the providers' lists now" />}
        {isLoading && <output className="block px-2 py-1 text-xs text-muted-foreground">Loading the models…</output>}
        {error && (
          <p className="px-2 py-1 text-xs text-destructive">
            Could not load the models: {error.message}{" "}
            <Button size="xs" variant="outline" onClick={() => void refetch()}>Try again</Button>
          </p>
        )}
        {data && !models.length && (
          <p className="px-2 py-1 text-xs text-muted-foreground">
            No model provider is set up on this server yet. An administrator adds one under Settings → Developer → Providers.
          </p>
        )}
        {data && models.length > 0 && !shown.length && (
          <p className="px-2 py-1 text-xs text-muted-foreground">No model matches “{query.trim()}”.</p>
        )}
        {groupByProvider(shown).map((group) => (
          <div key={group.provider} role="presentation">
            <p className="px-2 pt-1.5 text-xs font-medium text-muted-foreground" aria-hidden>{group.provider}</p>
            {group.models.map((model) => (
              <Option
                key={model.id}
                value={model.id}
                title={model.name}
                detail={`${group.provider} · ${priceText(model)}`}
                id={model.id}
              />
            ))}
          </div>
        ))}
      </RadioGroup>
    </div>
  );
}

export default ModelPicker;
