/**
 * The models a person may pick for a chat (GET /api/models): those of the
 * providers configured on this server, from their live lists, with price.
 * Pure: tested in logic.spec.ts.
 */

export interface ModelChoice {
  id: string;
  name: string;
  provider: string;
  provider_name: string;
  /** US dollars per million tokens; null when the provider does not say. */
  input_per_million: number | null;
  output_per_million: number | null;
  context: number;
  vision: boolean;
  default: boolean;
}

export interface ModelChoices {
  default: string;
  total: number;
  models: ModelChoice[];
}

type Raw = Record<string, unknown>;

const price = (value: unknown): number | null => (typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : null);

export function normalizeModels(raw: unknown): ModelChoices {
  const data: Raw = raw && typeof raw === "object" ? raw as Raw : {};
  const rows = Array.isArray(data.models) ? data.models : [];
  const models = rows
    .filter((row): row is Raw => Boolean(row) && typeof row === "object")
    .filter((row) => typeof row.id === "string" && row.id)
    .map((row) => {
      const id = String(row.id);
      const provider = typeof row.provider === "string" ? row.provider : "";
      return {
        id,
        name: typeof row.name === "string" && row.name ? row.name : id,
        provider,
        provider_name: typeof row.provider_name === "string" && row.provider_name ? row.provider_name : provider,
        input_per_million: price(row.input_per_million),
        output_per_million: price(row.output_per_million),
        context: typeof row.context === "number" ? row.context : 0,
        vision: row.vision === true,
        default: row.default === true,
      };
    });
  return {
    default: typeof data.default === "string" ? data.default : "",
    total: typeof data.total === "number" ? data.total : models.length,
    models,
  };
}

const dollars = (value: number) => `$${Number(value.toFixed(4))}`;

export function priceText(model: ModelChoice): string {
  const { input_per_million: input, output_per_million: output } = model;
  if (input === null || output === null) return "Price unknown";
  if (input === 0 && output === 0) return "Free (runs on a server you run)";
  return `${dollars(input)} in · ${dollars(output)} out per million tokens`;
}

export function groupByProvider(models: ModelChoice[]): { provider: string; models: ModelChoice[] }[] {
  const groups = new Map<string, ModelChoice[]>();
  for (const model of models) {
    const key = model.provider_name || model.provider || "Other";
    groups.set(key, [...(groups.get(key) ?? []), model]);
  }
  return [...groups].map(([provider, list]) => ({ provider, models: list }));
}
