/**
 * The share dialog as a chat's menu and an answer's actions open it: loaded the first
 * time it is opened, so the chat page does not carry the dialog and its preview. A load
 * that fails (offline, a dropped chunk) says so in place with Try again, never the
 * route's error page in place of the whole chat.
 */
import { Component, lazy, Suspense, useState, type ReactNode } from "react";
import { Button } from "@/components/ui/button";
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";
import { reloadIfStale } from "../../utils/staleBuild";
import type { ShareTarget } from "./api";

const load = () => import("./ShareDialog").then((module) => ({ default: module.ShareDialog }));

class Loaded extends Component<{ failed: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error) {
    console.error("The share dialog did not load:", error);
    // A tab opened before a deploy asks for a file the new build no longer has.
    void reloadIfStale();
  }

  render() {
    return this.state.failed ? this.props.failed : this.props.children;
  }
}

function NotLoaded({ onRetry, onClose }: { onRetry: () => void; onClose: () => void }) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>The share window did not load</DialogTitle>
          <DialogDescription>Check your connection, then try again. Nothing was shared.</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>Close</Button>
          <Button onClick={onRetry}>Try again</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

export function LazyShareDialog({ target, onClose }: { target: ShareTarget | null; onClose: () => void }) {
  // React keeps a lazy() that failed failed: each try loads through a new one.
  const [loader, setLoader] = useState(() => ({ ShareDialog: lazy(load), attempt: 0 }));
  if (!target) return null;
  const { ShareDialog, attempt } = loader;
  const retry = () => setLoader((now) => ({ ShareDialog: lazy(load), attempt: now.attempt + 1 }));
  return (
    <Loaded key={attempt} failed={<NotLoaded onRetry={retry} onClose={onClose} />}>
      <Suspense fallback={null}>
        <ShareDialog open onOpenChange={(open) => !open && onClose()} target={target} />
      </Suspense>
    </Loaded>
  );
}
