import { Component, type ErrorInfo, type ReactNode } from "react";
import { Link, useRouteError } from "react-router-dom";
import { TriangleAlert } from "lucide-react";
import { Button, buttonVariants } from "@/components/ui/button";
import { reloadIfStale } from "../utils/staleBuild";

/** A failed page: one plain sentence and two ways on, Reload and Go to chat. The
 * error itself is folded away for someone reporting it. */
function Failure({ error }: { error?: unknown }) {
  const message = error instanceof Error ? `${error.name}: ${error.message.slice(0, 200)}` : "";
  return (
    <div className="flex flex-1 items-center justify-center p-8">
      <div className="w-full max-w-md space-y-5 text-center">
        <div className="mx-auto flex size-14 items-center justify-center rounded-full bg-muted">
          <TriangleAlert className="size-7 text-destructive" aria-hidden />
        </div>
        <div>
          <h2 className="text-lg font-semibold">This page stopped working</h2>
          <p className="mt-1 text-sm text-muted-foreground">Reload the page, or go to the chat and carry on there.</p>
        </div>
        <div className="flex justify-center gap-2">
          <Button onClick={() => window.location.reload()}>Reload</Button>
          <Link to="/chat" className={buttonVariants({ variant: "outline" })}>Go to chat</Link>
        </div>
        {message && (
          <details className="text-left text-xs text-muted-foreground">
            <summary className="cursor-pointer py-1">Details for a report</summary>
            <p className="mt-1 break-words font-mono">{message}</p>
          </details>
        )}
      </div>
    </div>
  );
}

/** Catches a failing page so the rest of the app keeps working. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("A page failed:", error, info);
    // A tab opened before a deploy asks for code files the new build no longer
    // has; when the server now serves another build, load it.
    void reloadIfStale();
  }

  componentDidUpdate(previous: { resetKey?: string }) {
    if (previous.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (this.state.error) return <Failure error={this.state.error} />;
    return this.props.children;
  }
}

/** The router's error page (a route's code failed to load, for example after a deploy). */
export function RouteError() {
  const error = useRouteError();
  void reloadIfStale();
  return (
    <div className="flex min-h-dvh">
      <Failure error={error} />
    </div>
  );
}
