/**
 * Your saved prompts as the composer's "/" list can offer them (docs/my-knowledge.md).
 * `useSavedPrompts()` loads them once and keeps them a minute; `promptItems()` is the
 * pure part: the prompts whose name starts with what was typed after the slash, shaped
 * like a command so the list can show them beside MIZAN's own.
 *
 * Wiring in `Composer.tsx` (owned by another change): add
 *   const { prompts } = useSavedPrompts();
 * and append `...promptItems(prompts, slashWord)` to `slashItems`; picking one calls
 * `actions.setInput(item.text)` (and asks for its variables first when `item.variables`
 * is not empty: use `promptsApi.fill`, as Settings → Saved prompts does).
 */
import { useQuery } from "@tanstack/react-query";
import { promptsApi, type SavedPrompt } from "./api";

export const PROMPTS_KEY = ["my-prompts"] as const;

export interface PromptItem {
  name: string;
  description: string;
  prompt: true;
  skill: false;
  /** The saved prompt itself: its words and what it asks for. */
  text: string;
  variables: string[];
  id: string;
}

const START = 60;

export function promptItems(prompts: SavedPrompt[], slashWord: string | null): PromptItem[] {
  if (slashWord === null || !slashWord.startsWith("/")) return [];
  const typed = slashWord.slice(1).toLowerCase();
  return prompts
    .filter((item) => item.name.startsWith(typed))
    .sort((a, b) => a.name.localeCompare(b.name))
    .map((item) => {
      const words = item.text.replace(/\s+/g, " ").trim();
      const start = words.length > START ? `${words.slice(0, START - 1)}…` : words;
      return {
        name: `/${item.name}`,
        description: item.variables.length ? `${start} · asks for ${item.variables.join(", ")}` : start,
        prompt: true as const,
        skill: false as const,
        text: item.text,
        variables: item.variables,
        id: item.id,
      };
    });
}

export function useSavedPrompts() {
  const query = useQuery({
    queryKey: [...PROMPTS_KEY, "all"],
    staleTime: 60_000,
    queryFn: () => promptsApi.list(200, 0),
  });
  return { prompts: query.data?.prompts ?? [], loaded: query.isSuccess, error: query.isError };
}
