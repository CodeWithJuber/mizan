/**
 * The share dialog as a chat's menu and an answer's actions open it: loaded the first
 * time it is opened, so the chat page does not carry the dialog and its preview.
 */
import { lazy, Suspense } from "react";
import type { ShareTarget } from "./api";

const ShareDialog = lazy(() => import("./ShareDialog").then((module) => ({ default: module.ShareDialog })));

export function LazyShareDialog({ target, onClose }: { target: ShareTarget | null; onClose: () => void }) {
  if (!target) return null;
  return (
    <Suspense fallback={null}>
      <ShareDialog open onOpenChange={(open) => !open && onClose()} target={target} />
    </Suspense>
  );
}
