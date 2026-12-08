/**
 * Local runtimes on the providers page: llama.cpp, vLLM and LM Studio, each an
 * OpenAI-compatible server the administrator runs. MIZAN only connects to the URL
 * given; it never starts one. A key is sent only when one is saved.
 */
import { pendingChanges, type RuntimeSetting } from "../../utils/runtimeSettings";

export interface LocalRuntime {
  /** The provider's name in /api/providers. */
  name: "llamacpp" | "vllm" | "lmstudio";
  label: string;
  urlKey: string;
  keyKey: string;
  example: string;
  /** How the server is started, shown to copy; MIZAN never runs it. */
  start: string;
}

export const LOCAL_RUNTIMES: LocalRuntime[] = [
  {
    name: "llamacpp",
    label: "llama.cpp",
    urlKey: "LLAMACPP_URL",
    keyKey: "LLAMACPP_API_KEY",
    example: "http://127.0.0.1:9931",
    start: "llama-server -hf <repo>:<quant>",
  },
  {
    name: "vllm",
    label: "vLLM",
    urlKey: "VLLM_URL",
    keyKey: "VLLM_API_KEY",
    example: "http://127.0.0.1:8000",
    start: "vllm serve <model>",
  },
  {
    name: "lmstudio",
    label: "LM Studio",
    urlKey: "LMSTUDIO_URL",
    keyKey: "LMSTUDIO_API_KEY",
    example: "http://localhost:1234/v1",
    start: "lms server start --port 1234",
  },
];

/** The URL and key settings of one runtime, or null when the server does not offer them. */
export function runtimeSettings(
  settings: RuntimeSetting[],
  runtime: LocalRuntime,
): { url: RuntimeSetting; key: RuntimeSetting } | null {
  const url = settings.find((item) => item.key === runtime.urlKey);
  const key = settings.find((item) => item.key === runtime.keyKey);
  return url && key ? { url, key } : null;
}

/** What one runtime's form changes: the URL (cleared = off) and a new key, if typed. */
export function runtimeChanges(
  pair: { url: RuntimeSetting; key: RuntimeSetting },
  url: string,
  key: string,
): Record<string, string | boolean | null> {
  const typed = url.trim();
  // Clearing a URL the administrator saved removes it; one from .env is overridden with
  // an empty value, which turns the runtime off too.
  const nextUrl = !typed && pair.url.source === "admin" ? null : typed;
  return pendingChanges([pair.url, pair.key], { [pair.url.key]: nextUrl, [pair.key.key]: key });
}

/** A runtime counts as on once its URL is set. */
export const isOn = (pair: { url: RuntimeSetting }): boolean => Boolean((pair.url.value ?? "").trim());
