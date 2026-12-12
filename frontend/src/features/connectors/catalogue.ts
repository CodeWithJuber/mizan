/**
 * One search over the person's own connectors and the catalogue of ready apps,
 * and each connector's tools said in plain words. Pure: tested in catalogue.spec.ts.
 */
import type { Connector, ConnectorTool, Preset } from "./types";

const fold = (value: string) => value.normalize("NFKD").replace(/\p{M}/gu, "").toLowerCase();

/** Every word of the query appears somewhere in the fields (an empty query matches all). */
export function matches(query: string, fields: string[]): boolean {
  const words = fold(query).split(/\s+/).filter(Boolean);
  if (!words.length) return true;
  const haystack = fold(fields.join(" "));
  return words.every((word) => haystack.includes(word));
}

const connectorFields = (connector: Connector) => [
  connector.name,
  connector.slug,
  connector.url,
  connector.openapi?.title ?? "",
  ...connector.tools.flatMap((tool) => [tool.name, tool.description]),
];

export interface CatalogueHit {
  preset: Preset;
  /** The person already has a connector made from this app. */
  added: boolean;
}

export function searchCatalogue(query: string, connectors: Connector[], presets: Preset[]): { mine: Connector[]; presets: CatalogueHit[] } {
  const sources = new Set(connectors.map((connector) => connector.source));
  return {
    mine: connectors.filter((connector) => matches(query, connectorFields(connector))),
    presets: presets
      .filter((preset) => matches(query, [preset.name, preset.id, preset.description]))
      .map((preset) => ({ preset, added: sources.has(`preset:${preset.id}`) })),
  };
}

function names(tools: ConnectorTool[], shown = 3): string {
  const first = tools.slice(0, shown).map((tool) => tool.name);
  const rest = tools.length - first.length;
  if (rest <= 0) return first.length > 1 ? `${first.slice(0, -1).join(", ")} and ${first[first.length - 1]}` : first.join("");
  return `${first.join(", ")} and ${rest} more`;
}

const joined = (parts: string[]) => (parts.length > 1 ? `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}` : parts.join(""));

/** What the connector lets MIZAN do now, from its tools and the person's choices. */
export function plainWords(connector: Connector): string {
  if (!connector.tools.length) {
    return connector.transport === "agui"
      ? "Lets MIZAN send this outside agent a message and read its answer."
      : "Connect it to see what it lets MIZAN do.";
  }
  const usable = connector.tools.filter((tool) => tool.enabled && !tool.held && tool.policy !== "never");
  if (!usable.length) return "MIZAN can use none of its tools now: each is off, held or set to never.";
  const reads = usable.filter((tool) => tool.read_only);
  const asked = usable.filter((tool) => !tool.read_only && tool.policy === "ask");
  const free = usable.filter((tool) => !tool.read_only && tool.policy === "allow");
  const parts = [
    ...(reads.length ? [`look things up (${names(reads)})`] : []),
    ...(asked.length ? [`make changes after asking you (${names(asked)})`] : []),
    ...(free.length ? [`make changes without asking (${names(free)})`] : []),
  ];
  const held = connector.tools.filter((tool) => tool.held).length;
  const heldText = held ? ` ${held} ${held === 1 ? "tool is" : "tools are"} held until you trust ${held === 1 ? "it" : "them"}.` : "";
  return `Lets MIZAN ${joined(parts)}.${heldText}`;
}
