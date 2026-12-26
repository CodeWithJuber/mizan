/** Appearance: light, dark, or follow the device; and whether developer tools show. */
import { Monitor, Moon, Sun } from "lucide-react";
import { cn } from "@/lib/utils";
import { useTheme, type ThemeMode } from "../hooks/useTheme";
import { PageHeader } from "../app/PageHeader";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { useDeveloperMode } from "../hooks/useDeveloperMode";

const MODES: { mode: ThemeMode; label: string; icon: typeof Sun }[] = [
  { mode: "light", label: "Light", icon: Sun },
  { mode: "dark", label: "Dark", icon: Moon },
  { mode: "system", label: "Same as device", icon: Monitor },
];

export default function AppearancePage() {
  const { theme, setTheme } = useTheme();
  const [developerMode, setDeveloperMode] = useDeveloperMode();
  return (
    <div className="page-wrapper">
      <PageHeader sub title="Appearance" description="How MIZAN looks on this device." />
      <div className="page-body">
        <div role="radiogroup" aria-label="Theme" className="grid max-w-xl grid-cols-3 gap-3">
          {MODES.map(({ mode, label, icon: Icon }) => (
            <button
              key={mode}
              type="button"
              role="radio"
              aria-checked={theme === mode}
              onClick={() => setTheme(mode)}
              className={cn(
                "flex flex-col items-center gap-2 rounded-xl border bg-card p-4 text-sm transition-colors hover:bg-muted/50 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50",
                theme === mode && "border-primary ring-2 ring-primary/30",
              )}
            >
              <Icon className="size-5 text-brand" />
              {label}
            </button>
          ))}
        </div>
        <div className="flex max-w-xl items-start justify-between gap-4 rounded-xl border bg-card p-4">
          <div className="space-y-1">
            <Label htmlFor="developer-mode">Developer mode</Label>
            <p id="developer-mode-hint" className="text-sm text-muted-foreground">
              Shows the developer tools you may use: the server, model and quality pages under Settings, and Debug
              compare in the chat's + menu. Off keeps the menus to what everyone uses.
            </p>
          </div>
          <Switch id="developer-mode" aria-describedby="developer-mode-hint" checked={developerMode}
            onCheckedChange={setDeveloperMode} />
        </div>
      </div>
    </div>
  );
}
