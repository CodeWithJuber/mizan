/**
 * After a run that took over a minute, one quiet offer to turn on notices for
 * this device, so the next long answer can say it is ready (a run goes on when
 * the tab closes, docs/bab.md). Shown only where push works and is off; Not now
 * is remembered in this browser.
 */
import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { addToast } from "../../components/Toast";
import { useApi } from "../../hooks/useApi";
import { pushState, turnOnPush } from "../../utils/push";
import { useChatState } from "./ChatProvider";

/** A run longer than this earns the offer. */
export const LONG_RUN_MS = 60_000;
const DISMISSED = "mizan_push_offer";

function dismissed(): boolean {
  try {
    return localStorage.getItem(DISMISSED) === "not_now";
  } catch {
    return false; // storage blocked: the offer can still be declined for this visit
  }
}

export function PushOffer() {
  const { runProgress, streaming } = useChatState();
  const api = useApi();
  const started = useRef<number | undefined>(undefined);
  const [shown, setShown] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (runProgress) {
      started.current = runProgress.startedAt;
      return;
    }
    const from = started.current;
    started.current = undefined;
    if (from === undefined || streaming) return;
    const long = Date.now() - from > LONG_RUN_MS && !dismissed();
    let live = true;
    // The answer to "is push off here?" arrives in a callback, so the offer is set (or cleared
    // after a short run) there, never synchronously in the effect.
    (long ? pushState() : Promise.resolve("skipped")).then(
      (state) => {
        if (live) setShown(state === "off");
      },
      () => undefined, // no offer when the browser cannot say
    );
    return () => {
      live = false;
    };
  }, [runProgress, streaming]);

  // While a run is going the offer is out of the way; it comes back only after a run that earns it.
  if (!shown || runProgress || streaming) return null;

  const notNow = () => {
    try {
      localStorage.setItem(DISMISSED, "not_now");
    } catch {
      // Storage blocked: hidden for this visit only.
    }
    setShown(false);
  };

  const turnOn = async () => {
    setBusy(true);
    try {
      if (await turnOnPush(api)) addToast({ type: "success", title: "Notifications are on for this device" });
      setShown(false);
    } catch (error) {
      addToast({
        type: "error",
        title: "Notifications not turned on",
        description: `${(error as Error).message}. You can try again in Settings → Channels.`,
      });
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-label="Notices on this device" className="mx-auto mb-2 w-full max-w-3xl rounded-lg border bg-muted px-3 py-2 text-sm">
      <p className="font-medium">Want a notice when a long answer is ready?</p>
      <p className="text-muted-foreground">
        MIZAN keeps working after you close the tab. This device can tell you when the answer is ready.
      </p>
      <div className="mt-2 flex gap-2">
        <Button size="sm" variant="outline" disabled={busy} onClick={() => void turnOn()}>Turn on</Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={notNow}>Not now</Button>
      </div>
    </section>
  );
}
