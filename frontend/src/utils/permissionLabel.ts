/** A skill's permission in plain words (#131): the server's keys are "area:action[:scope]". */
const LABELS: Record<string, string> = {
  "network_access": "Uses the internet",
  "file_read": "Reads files",
  "file_write": "Writes files",
  "file_access": "Reads and writes files",
  "sandbox_exec": "Runs code in your sandbox",
  "sandbox:browser": "Uses a browser in your sandbox",
  "calendar_access": "Reads your calendar",
  "calendar:read": "Reads your calendar",
  "calendar:write": "Adds to your calendar",
  "shell:git": "Runs git commands",
  "shell:docker": "Runs Docker commands",
  "shell:npm": "Runs npm commands",
  "shell:pip": "Installs Python packages",
  "workspace:read:own": "Reads your project",
  "workspace:write:own": "Changes files in your project",
  "workspace:execute:isolated": "Runs commands in your project's sandbox",
  "research:read:pinned": "Reads pinned sources",
  "research:resolve:declared": "Looks up declared sources",
  "phone:call": "Places phone calls",
  "phone:text": "Sends text messages",
  "agent_manage": "Manages agents",
  "plugin_manage": "Manages plugins",
};

export function permissionLabel(key: string): string {
  const label = LABELS[key] ?? LABELS[key.replace("_", ":")];
  if (label) return label;
  const words = key.replace(/[:_]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}
