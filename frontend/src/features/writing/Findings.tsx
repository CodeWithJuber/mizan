/**
 * What MIZAN checked on a suggestion, folded into one muted row as chat shows it
 * under an answer: what the Truth Gate (Sidq) corrected, which sources were asked
 * (Ahl al-Dhikr), any instruction in the passage Amanah ignored, and the links found.
 */
import { useState } from "react";
import { ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { ahlHeadline, ahlLines, isAhl, type AhlReport } from "../../utils/ahl";
import { amanahHeadline, isAmanah, kindLabels } from "../../utils/amanah";
import { isSidq, sidqHeadline, sidqLines, sidqLinksNote } from "../../utils/sidq";
import type { WritingFindings, WritingSource } from "./api";

const web = (url: string) => /^https?:\/\//i.test(url);

/** The headlines and detail lines of a suggestion's findings; empty when there is nothing to say. */
export function findingsView(findings: WritingFindings, sources: WritingSource[]) {
  const headlines: string[] = [];
  const lines: { text: string; url?: string }[] = [];
  if (findings.truncated) headlines.push("The answer reached its length limit");
  if (isSidq(findings.sidq)) {
    headlines.push(sidqHeadline(findings.sidq));
    const note = sidqLinksNote(findings.sidq);
    if (note) lines.push({ text: note });
    lines.push(...sidqLines(findings.sidq).map((text) => ({ text })));
  }
  if (isAmanah(findings.amanah)) {
    headlines.push(amanahHeadline(findings.amanah));
    lines.push(...kindLabels(findings.amanah).map((kind) => ({ text: `Ignored an instruction that ${kind}` })));
  }
  if (isAhl(findings.ahl)) {
    const ahl: AhlReport & { deen?: boolean } = findings.ahl;
    headlines.push(ahlHeadline(ahl));
    if (ahl.deen) lines.push({ text: "A passage about the deen: asked only of what you settled before, never Wikipedia or the web" });
    // The sources list below gives each link once.
    if (!sources.length) lines.push(...ahlLines(ahl));
  } else if (findings.ahl && typeof findings.ahl === "object" && (findings.ahl as { off?: boolean }).off) {
    headlines.push("Sources are not asked on this server");
  }
  // Every source is listed; only a web address becomes a link (`href`), anything
  // else is shown as text.
  return {
    headlines,
    lines,
    sources: sources.map((source) => ({ ...source, href: typeof source.url === "string" && web(source.url) ? source.url : undefined })),
  };
}

export function Findings({ findings, sources }: { findings: WritingFindings; sources: WritingSource[] }) {
  const [open, setOpen] = useState(false);
  const view = findingsView(findings, sources);
  if (!view.headlines.length && !view.sources.length) {
    return <p className="text-xs text-muted-foreground">Checked: nothing to correct or note.</p>;
  }
  const detail = view.lines.length > 0 || view.sources.length > 0;
  return (
    <div className="text-xs text-muted-foreground">
      <button
        type="button"
        aria-expanded={open}
        disabled={!detail}
        onClick={() => setOpen((value) => !value)}
        className="flex items-start gap-1 rounded-sm text-left hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none disabled:hover:text-muted-foreground"
      >
        {detail && <ChevronRight className={cn("mt-px size-3.5 shrink-0 transition-transform motion-reduce:transition-none", open && "rotate-90")} aria-hidden />}
        <span>{view.headlines.join(" · ") || `Sources: ${view.sources.length}`}</span>
      </button>
      {open && detail && (
        <div className="mt-1 space-y-1 pl-4">
          {view.lines.length > 0 && (
            <ul className="space-y-0.5">
              {view.lines.map((line, index) => (
                <li key={index} dir="auto" className="break-words">
                  {line.url && web(line.url) ? (
                    <a href={line.url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-foreground">{line.text}</a>
                  ) : line.text}
                </li>
              ))}
            </ul>
          )}
          {view.sources.length > 0 && (
            <ul aria-label="Sources" className="space-y-1">
              {view.sources.map((source, index) => (
                <li key={`${source.url}-${index}`} dir="auto" className="break-words">
                  <span className="font-medium text-foreground">{source.verdict === "supported" ? "Supports" : "Says otherwise"}:</span>{" "}
                  {source.href ? (
                    <a href={source.href} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2 hover:text-foreground">
                      {source.title || source.href}
                    </a>
                  ) : (
                    <span>{source.title || source.url || "A source with no web address"}</span>
                  )}
                  {source.quote && <span> — “{source.quote}”</span>}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
