/**
 * A shared snapshot as its reader sees it: the messages in order, each answer with
 * what MIZAN did and what it checked, folded under it. Used by the public page and
 * by the share dialog's preview, so the person sees exactly what a reader will.
 *
 * Links in shared text open in a new tab with no referrer, and a picture the text
 * points at elsewhere is not loaded (a reader's address is never sent to it).
 */
import { useMemo, type ComponentProps } from "react";
import { Markdown, type Components } from "../../components/Markdown";
import { isIsnad, plainHeadline, gradeTerms } from "../../utils/isnad";
import { isSidq, sidqHeadline, sidqLines } from "../../utils/sidq";
import { isAhl, ahlHeadline, ahlLines } from "../../utils/ahl";
import type { SharedMessage, SharedView } from "./api";
import { stepLine, webLink } from "./logic";

const SAFE_PARTS = {
  a: ({ href, children }: ComponentProps<"a">) => {
    const url = webLink(href);
    return url ? (
      <a href={url} target="_blank" rel="noopener noreferrer nofollow ugc" referrerPolicy="no-referrer">
        {children}
      </a>
    ) : (
      <span>{children}</span>
    );
  },
  img: ({ alt }: ComponentProps<"img">) => (
    <span className="text-muted-foreground">[picture{alt ? `: ${alt}` : ""}, not loaded here]</span>
  ),
} as unknown as Partial<Components>;

function Checks({ message }: { message: SharedMessage }) {
  const isnad = isIsnad(message.isnad) ? message.isnad : null;
  const sidq = isSidq(message.sidq) ? message.sidq : null;
  const ahl = isAhl(message.ahl) ? message.ahl : null;
  const steps = message.steps ?? [];
  const sources = message.sources ?? [];
  if (!steps.length && !sources.length && !isnad && !sidq && !ahl) return null;
  const summary = [
    steps.length ? `${steps.reduce((sum, step) => sum + step.count, 0)} step(s)` : "",
    sources.length ? `${sources.length} source(s)` : "",
    isnad?.claims ? plainHeadline(isnad) : "",
  ].filter(Boolean).join(" · ");
  return (
    <details className="mt-2 rounded-lg border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
      <summary className="cursor-pointer select-none py-1 font-medium text-foreground">
        What MIZAN did and checked{summary ? `: ${summary}` : ""}
      </summary>
      <div className="space-y-3 pt-2">
        {steps.length > 0 && (
          <section aria-label="Steps">
            <h4 className="font-medium text-foreground">Steps</h4>
            <ul className="list-disc ps-5">
              {steps.map((step, index) => <li key={index}>{stepLine(step)}</li>)}
            </ul>
          </section>
        )}
        {sources.length > 0 && (
          <section aria-label="Sources">
            <h4 className="font-medium text-foreground">Sources</h4>
            <ul className="list-disc ps-5">
              {sources.map((source) => (
                <li key={source.url}>
                  <a className="underline" href={source.url} target="_blank" rel="noopener noreferrer nofollow ugc" referrerPolicy="no-referrer" dir="auto">
                    {source.title || source.url}
                  </a>
                </li>
              ))}
            </ul>
          </section>
        )}
        {isnad && isnad.claims > 0 && (
          <section aria-label="Claims graded">
            <h4 className="font-medium text-foreground">
              Claims graded (Isnad, <span lang="ar" className="font-arabic">إسناد</span>)
            </h4>
            <p title={gradeTerms(isnad)}>{plainHeadline(isnad)}</p>
          </section>
        )}
        {sidq && (
          <section aria-label="Truth Gate">
            <h4 className="font-medium text-foreground">{sidqHeadline(sidq)}</h4>
            <ul className="list-disc ps-5">
              {sidqLines(sidq).map((line, index) => <li key={index} dir="auto">{line}</li>)}
            </ul>
          </section>
        )}
        {ahl && (
          <section aria-label="Sources asked">
            <h4 className="font-medium text-foreground">{ahlHeadline(ahl)}</h4>
            <ul className="list-disc ps-5">
              {ahlLines(ahl).map((line, index) => {
                const url = webLink(line.url);
                return (
                  <li key={index} dir="auto">
                    {url ? (
                      <a className="underline" href={url} target="_blank" rel="noopener noreferrer nofollow ugc" referrerPolicy="no-referrer">
                        {line.text}
                      </a>
                    ) : line.text}
                  </li>
                );
              })}
            </ul>
          </section>
        )}
      </div>
    </details>
  );
}

export function SnapshotMessages({
  view,
  imageUrl,
}: {
  view: SharedView;
  /** How a shared image is fetched; without it images are named, not shown. */
  imageUrl?: (sha: string) => string;
}) {
  const messages = view.messages ?? [];
  const parts = useMemo(() => SAFE_PARTS, []);
  return (
    <div className="space-y-4">
      {view.omitted ? (
        <p className="text-xs text-muted-foreground">
          {view.omitted} earlier message(s) are not in this snapshot.
        </p>
      ) : null}
      {messages.map((message, index) => (
        <article
          key={index}
          aria-label={message.role === "user" ? "Question" : "Answer"}
          className={message.role === "user" ? "rounded-xl bg-muted px-3 py-2" : "px-1"}
        >
          {message.role === "user" ? (
            <p className="mb-1 text-xs font-medium text-muted-foreground">Question</p>
          ) : (
            <p className="mb-1 flex flex-wrap gap-x-2 text-xs text-muted-foreground">
              <span className="font-medium">Answer from MIZAN</span>
              <span>Written with AI; it may contain mistakes.</span>
            </p>
          )}
          {message.images?.length ? (
            <div className="mb-2 flex flex-wrap gap-2">
              {message.images.map((image) =>
                imageUrl ? (
                  <img
                    key={image.sha}
                    src={imageUrl(image.sha)}
                    alt={message.role === "user" ? "Sent with the question" : "Sent with the answer"}
                    loading="lazy"
                    referrerPolicy="no-referrer"
                    className="max-h-64 max-w-full rounded-lg border border-border object-contain"
                  />
                ) : (
                  <span key={image.sha} className="rounded-md border border-border px-2 py-1 text-xs text-muted-foreground">
                    Picture
                  </span>
                ),
              )}
            </div>
          ) : null}
          {message.text ? <Markdown content={message.text} components={parts} /> : null}
          {message.cut ? (
            <p className="mt-1 text-xs text-muted-foreground">
              This message is longer than a shared link holds: its end and its checks are not in this copy.
            </p>
          ) : null}
          {message.role === "assistant" && <Checks message={message} />}
        </article>
      ))}
    </div>
  );
}
