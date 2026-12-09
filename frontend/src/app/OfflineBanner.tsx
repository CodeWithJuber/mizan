/** A banner while the browser is offline; it goes as soon as the connection is back. */
import { useEffect, useState } from "react";
import { WifiOff } from "lucide-react";

function online(): boolean {
  return typeof navigator === "undefined" || navigator.onLine !== false;
}

export function OfflineBanner() {
  const [isOnline, setOnline] = useState(online);
  useEffect(() => {
    const update = () => setOnline(online());
    window.addEventListener("online", update);
    window.addEventListener("offline", update);
    update();
    return () => {
      window.removeEventListener("online", update);
      window.removeEventListener("offline", update);
    };
  }, []);
  if (isOnline) return null;
  return (
    <div role="status" className="flex shrink-0 items-center gap-2 border-b bg-muted px-4 py-2 text-sm">
      <WifiOff className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <span>
        You are offline. A run you started keeps going on the server; its answer shows here when the connection is
        back.
      </span>
    </div>
  );
}
