/**
 * A shared snapshot (/s/<code>), read with no account and none of the app around it
 * (docs/sharing.md). The code in the address is the only credential: the page sends
 * no referrer, asks search engines not to index it, and links only to MIZAN itself
 * ("Made with MIZAN"), never into anyone's chats.
 */
import { useEffect, useState } from "react";
import { Download } from "lucide-react";
import { useTheme } from "../hooks/useTheme";
import { publicShare, type SharedView } from "../features/share/api";
import { kindWords, shareCode, sizeWords, takenWords } from "../features/share/logic";
import { SnapshotMessages } from "../features/share/SnapshotView";

/** One <meta> for this page only; the app's own pages keep theirs. */
function useMeta(name: string, content: string) {
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = name;
    meta.content = content;
    document.head.appendChild(meta);
    return () => meta.remove();
  }, [name, content]);
}

export default function SharePage() {
  useTheme();
  useMeta("referrer", "no-referrer");
  useMeta("robots", "noindex, nofollow");
  const code = shareCode(window.location.pathname) ?? "";
  const [view, setView] = useState<SharedView | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    document.title = "MIZAN · Shared snapshot";
    let live = true;
    publicShare
      .read(code)
      .then((found) => {
        if (!live) return;
        setView(found);
        document.title = `${found.title || "Shared snapshot"} · MIZAN`;
      })
      .catch((exc: unknown) => {
        if (!live) return;
        const status = exc && typeof exc === "object" && "status" in exc ? (exc as { status: number }).status : 0;
        setError(
          status === 404
            ? "This link does not open: it was turned off, it expired, or it was copied wrong. Ask the person who sent it for a new one."
            : status === 429
              ? "Too many requests from here just now. Wait a minute, then reload the page."
              : "The snapshot could not be loaded. Check your connection and reload the page.",
        );
      });
    return () => {
      live = false;
    };
  }, [code]);

  return (
    <div className="min-h-dvh bg-background text-foreground">
      <main className="mx-auto w-full max-w-3xl space-y-4 px-4 py-6 sm:py-10">
        <header className="space-y-1 border-b border-border pb-4">
          <p className="text-xs text-muted-foreground" aria-live="polite">
            {view ? `${takenWords(view.taken)} · ${kindWords(view.kind)}` : "Shared snapshot"}
          </p>
          <h1 dir="auto" className="text-xl font-semibold">{view?.title || "Shared from MIZAN"}</h1>
          <p className="text-xs text-muted-foreground">
            A read-only copy someone shared. It does not change when their chat does.
          </p>
        </header>

        {!view && !error && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
        {error && <p role="alert" className="rounded-lg border border-border p-3 text-sm">{error}</p>}

        {view?.file && (
          <section aria-label="Shared file" className="card space-y-3 p-4">
            <p className="text-sm">
              <span dir="auto" className="font-medium">{view.file.name}</span>{" "}
              <span className="text-muted-foreground">({sizeWords(view.file.size)})</span>
            </p>
            <a
              href={publicShare.file(code)}
              download={view.file.name}
              referrerPolicy="no-referrer"
              className="inline-flex h-9 items-center gap-2 rounded-lg bg-primary px-3 text-sm font-medium text-primary-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            >
              <Download className="size-4" aria-hidden /> Download the file
            </a>
            <p className="text-xs text-muted-foreground">
              The file is saved to your device as it is; open it only if you trust the person who shared it.
            </p>
          </section>
        )}

        {view && !view.file && (
          <SnapshotMessages view={view} imageUrl={(sha) => publicShare.image(code, sha)} />
        )}

        <footer className="border-t border-border pt-4 text-xs text-muted-foreground">
          <a href="/" className="underline underline-offset-2 hover:text-foreground">Made with MIZAN</a>
        </footer>
      </main>
    </div>
  );
}
