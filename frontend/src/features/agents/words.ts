/**
 * Plain words for the Arabic names agents carry. The Arabic name stays as a tooltip,
 * so a person who knows it still finds it.
 */
import { NAFS_LEVELS } from "../../components/AgentCard";

const ROLE_WORDS: Record<string, { plain: string; term: string }> = {
  khalifah: { plain: "Leads the team", term: "Khalifah" },
  wakil: { plain: "General agent", term: "Wakil" },
  mubashir: { plain: "Web and browsing", term: "Mubashir" },
  mundhir: { plain: "Research", term: "Mundhir" },
  katib: { plain: "Writing and code", term: "Katib" },
  rasul: { plain: "Messages", term: "Rasul" },
};

/** What an agent of this kind does; `term` is its Arabic name (null for a kind with none). */
export function roleWords(role: string | undefined): { plain: string; term: string | null } {
  const known = role ? ROLE_WORDS[role] : undefined;
  return known ?? { plain: role || "Agent", term: null };
}

/** The agent's level out of seven; `term` names its Nafs stage. */
export function levelWords(level: number): { plain: string; term: string } {
  const stage = Math.min(7, Math.max(1, Math.round(level) || 1));
  const nafs = NAFS_LEVELS[stage];
  return { plain: `Level ${stage} of 7`, term: `Nafs stage: ${nafs.latin} (${nafs.desc.toLowerCase()})` };
}
