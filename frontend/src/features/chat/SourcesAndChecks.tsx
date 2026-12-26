/**
 * Everything MIZAN knows about where an answer came from, in one quiet row
 * under it: the Isnad grades of its claims, what the Truth Gate (Sidq)
 * corrected, which sources were asked (Ahl al-Dhikr), what was recalled from
 * other chats, any injected instruction Amanah ignored, whether the work
 * drifted from its project's or watcher's goal (Niyyah, a note only), what a
 * Deep research run's angles cited and which of them failed or did not run, and
 * the model's usage. One click opens the details; nothing is hidden, only folded.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { BookOpen, ChevronRight, Compass, History, Scale, ShieldAlert, Telescope } from "lucide-react";
import { cn } from "@/lib/utils";
import type { CognitiveMetadata, MessageUsageMeta } from "../../types";
import { amanahHeadline, isAmanah, kindLabels } from "../../utils/amanah.ts";
import { GRADES, gradeTerms, isIsnad, plainHeadline, segments } from "../../utils/isnad.ts";
import { isSidq, sidqHeadline, sidqLines, sidqLinksNote } from "../../utils/sidq.ts";
import { ahlHeadline, ahlLines, isAhl } from "../../utils/ahl.ts";
import { recalledFor, recalledHeadline, recalledLines } from "../../utils/recalled.ts";
import { goalSource, isNiyyah, niyyahHeadline } from "../../utils/niyyah.ts";
import { whoAnswered } from "./whoAnswered";
import { cognitiveMetrics, fmtCost, fmtTokens, promptTokens, usageMetrics } from "../../utils/responseMetrics.ts";
import IsnadView from "../../components/IsnadView";

interface Props {
  meta?: MessageUsageMeta;
  cognitive?: CognitiveMetadata;
  /** Debug mode shows the raw metadata and the heuristic diagnostics too. */
  debug?: boolean;
}

/** A Deep research run's report on the answer's usage (intent/2026-11-30-deep-research-team, wire contract). */
interface ResearchAngle {
  id: string;
  objective: string;
  status: "done" | "failed" | "not_run";
  error?: string;
}

interface ResearchReport {
  angles: ResearchAngle[];
  sources: { url: string; title: string | null; angle: string }[];
  /** Links the reports cited that their researcher never opened: dropped. */
  unopened: number;
  tokens: number;
  cost_usd: number;
  stopped: null | "run_cap" | "budget";
}

function isResearch(value: unknown): value is ResearchReport {
  if (!value || typeof value !== "object") return false;
  const report = value as Partial<ResearchReport>;
  return Array.isArray(report.angles) && Array.isArray(report.sources);
}

const plural = (count: number, word: string) => `${count} ${word}${count === 1 ? "" : "s"}`;
const finite = (value: unknown): value is number => typeof value === "number" && Number.isFinite(value) && value > 0;

/** What the row shows of a report, each item checked: a source is kept only as an http(s) link. */
function researchView(report: ResearchReport) {
  const angles = report.angles.filter((angle): angle is ResearchAngle =>
    Boolean(angle) && typeof angle.objective === "string" && angle.objective.trim() !== "");
  const sources = report.sources.filter((source) =>
    Boolean(source) && typeof source.url === "string" && /^https?:\/\//i.test(source.url));
  const failed = angles.filter((angle) => angle.status === "failed");
  const notRun = angles.filter((angle) => angle.status === "not_run");
  const missing = [failed.length ? `${failed.length} failed` : "", notRun.length ? `${notRun.length} not run` : ""]
    .filter(Boolean).join(", ");
  const summary = `${plural(angles.length, "angle")}${missing ? ` (${missing})` : ""}, ${plural(sources.length, "source")}`;
  return { angles, sources, failed, notRun, summary, unopened: finite(report.unopened) ? Math.round(report.unopened) : 0 };
}

/** One model call of the answer: its model, tokens and cost, as reported (FR-004). */
function callLine(call: MessageUsageMeta): string {
  const tokens = [
    typeof call.input_tokens === "number" ? `${fmtTokens(promptTokens(call) ?? call.input_tokens)} in` : "",
    typeof call.output_tokens === "number" ? `${fmtTokens(call.output_tokens)} out` : "",
  ].filter(Boolean).join(" / ");
  const cost = typeof call.cost_usd === "number" && Number.isFinite(call.cost_usd)
    ? fmtCost(call.cost_usd, call.cost_estimated) : "";
  return [call.model || "model not reported", tokens, cost].filter(Boolean).join(" · ");
}

function Chip({ children, tone, title, wrap }: { children: React.ReactNode; tone?: "warning"; title?: string; wrap?: boolean }) {
  return (
    <span
      title={title}
      className={cn(
        "inline-flex items-center gap-1",
        // A long model name and its usage may break at spaces: a phone is narrower than they are.
        wrap ? "max-w-full whitespace-normal" : "whitespace-nowrap",
        tone === "warning" ? "text-amber-800 dark:text-warning" : "text-muted-foreground",
      )}
    >
      {children}
    </span>
  );
}

function Section({ title, tooltip, children }: { title: string; tooltip?: string; children: React.ReactNode }) {
  return (
    <section className="space-y-1">
      <h4 className="text-xs font-medium text-foreground" title={tooltip}>{title}</h4>
      {children}
    </section>
  );
}

export function SourcesAndChecks({ meta, cognitive, debug = false }: Props) {
  const [open, setOpen] = useState(false);
  const recalled = recalledLines(meta?.recalled);
  const isnad = isIsnad(meta?.isnad) && meta.isnad.claims ? meta.isnad : null;
  const sidq = isSidq(meta?.sidq) ? meta.sidq : null;
  const ahl = isAhl(meta?.ahl) ? meta.ahl : null;
  const amanah = isAmanah(meta?.amanah) ? meta.amanah : null;
  // Niyyah speaks only when the drift alarm is on: steady work needs no note.
  const niyyah = isNiyyah(meta?.niyyah) && meta.niyyah.alarm ? meta.niyyah : null;
  const reported = meta && "research" in meta ? meta.research : undefined;
  const research = isResearch(reported) ? { report: reported, ...researchView(reported) } : null;
  const usage = usageMetrics(meta);
  const who = whoAnswered(meta?.lisan);
  const calls = Array.isArray(meta?.calls) ? meta.calls : [];
  const measured = debug && cognitive ? cognitiveMetrics(cognitive) : null;
  // Debug diagnostics count only when something was measured: no row opens onto nothing.
  const diagnostics = measured && (measured.pills.length > 0 || measured.details.length > 0) ? measured : null;
  const tokens = [
    meta?.input_tokens ? `${fmtTokens(promptTokens(meta) ?? meta.input_tokens)} in` : "",
    meta?.output_tokens ? `${fmtTokens(meta.output_tokens)} out` : "",
  ].filter(Boolean).join(" / ");
  const cost = meta?.cost_usd != null && Number.isFinite(meta.cost_usd) && meta.cost_usd >= 0
    ? fmtCost(meta.cost_usd, meta.cost_estimated) : "";
  // BYO cap alert (Loop 5): speaks only at warning/exceeded; ok/none is quiet.
  const billing = meta?.billing;
  const capWarning = billing?.cap_alert === "warning_80" || billing?.cap_alert === "exceeded_100"
    ? billing : null;

  if (!isnad && !sidq && !ahl && !amanah && !niyyah && !research && !recalled.length && !usage.parts.length && !diagnostics && !capWarning && !who) return null;

  return (
    <div className="mt-2 text-xs">
      <button
        type="button"
        onClick={() => setOpen((value) => !value)}
        aria-expanded={open}
        className="group/sources -ml-1 flex max-w-full flex-wrap items-center gap-x-3 gap-y-1 rounded-md px-1 py-0.5 text-left hover:bg-muted/60"
        title={open ? "Hide sources and checks" : "Show sources and checks"}
      >
        {isnad && (
          <Chip>
            <span className="inline-flex h-1.5 w-12 overflow-hidden rounded-full bg-muted" aria-hidden>
              {segments(isnad).map((bar, index) => (
                <span
                  key={bar.grade}
                  style={{ width: `${bar.share * 100}%`, background: GRADES[bar.grade].color, marginLeft: index ? 1 : 0 }}
                />
              ))}
            </span>
            <span title={`Isnad grades: ${gradeTerms(isnad)}`}>{plainHeadline(isnad)}</span>
          </Chip>
        )}
        {sidq && (
          <Chip title="Sidq, the truth gate">
            <Scale className="size-3" aria-hidden />
            {sidqHeadline(sidq).replace(/^Truth Gate: /, "")}
          </Chip>
        )}
        {ahl && (
          <Chip title="Ahl al-Dhikr: MIZAN asked its sources">
            <BookOpen className="size-3" aria-hidden />
            {ahlHeadline(ahl).replace(/^Sources asked: /, "sources: ").replace(/ — .*$/, "")}
          </Chip>
        )}
        {research && (
          <Chip>
            <Telescope className="size-3" />
            research: {research.summary}
          </Chip>
        )}
        {recalled.length > 0 && (
          <Chip>
            <History className="size-3" />
            {recalled.length} recalled
          </Chip>
        )}
        {amanah && (
          <Chip tone="warning" title="Amanah: outside text is read as data">
            <ShieldAlert className="size-3" aria-hidden />
            {amanah.ignored === 1 ? "1 injected instruction ignored" : `${amanah.ignored} injected instructions ignored`}
          </Chip>
        )}
        {niyyah && (
          <Chip tone="warning" title="Niyyah: the work read against its goal">
            <Compass className="size-3" aria-hidden />
            {niyyahHeadline(niyyah)}
          </Chip>
        )}
        {capWarning && (
          <Chip tone="warning" title="Your spending cap">
            {capWarning.cap_alert === "exceeded_100" ? "spending cap reached" : "near your spending cap"}
          </Chip>
        )}
        {who && <Chip title={who.title} wrap>{who.label}</Chip>}
        {(meta?.model || tokens || cost) && (
          <Chip wrap>
            <span className="font-mono">{[meta?.model, tokens, cost].filter(Boolean).join(" · ")}</span>
          </Chip>
        )}
        {/* Nothing else to name: the row says what it holds, never a bare "Details". */}
        {!isnad && !sidq && !ahl && !amanah && !niyyah && !research && !recalled.length && !meta?.model && !tokens && !cost && !capWarning && !who && (
          <Chip>{usage.parts.length ? usage.parts.join(" · ") : "Diagnostics (debug)"}</Chip>
        )}
        <ChevronRight className={cn("size-3 text-muted-foreground transition-transform", open && "rotate-90")} />
      </button>

      {open && (
        <div className="mt-2 space-y-3 rounded-lg border bg-card p-3 leading-relaxed text-muted-foreground">
          {isnad && (
            <Section title="Sources — what supports each claim" tooltip="Isnad: each claim graded sahih, hasan, da'if or mawdu'">
              <IsnadView isnad={isnad} compact />
            </Section>
          )}
          {sidq && (
            <Section title={sidqHeadline(sidq)} tooltip="Sidq: what MIZAN proved before showing the answer">
              <p>
                Before showing this answer MIZAN checked what it could prove: arithmetic, quoted Quran and hadith text,
                and actions claimed without a receipt. It never opens a link the model wrote.
              </p>
              {sidqLinksNote(sidq) && <p>{sidqLinksNote(sidq)}</p>}
              {sidqLines(sidq).length > 0 && (
                <ul className="space-y-0.5 font-mono text-xs">
                  {sidqLines(sidq).map((line) => <li key={line} className="break-words">{line}</li>)}
                </ul>
              )}
            </Section>
          )}
          {ahl && (
            <Section title={ahlHeadline(ahl)} tooltip="Ahl al-Dhikr: ask the people of knowledge (16:43)">
              <p>
                This answer was in the language model's own words, so MIZAN asked its sources about each claim: what it
                settled before, then Wikipedia and a web search. What a source settled is kept for next time.
              </p>
              <ul className="space-y-0.5 font-mono text-xs">
                {ahlLines(ahl).map((line) => (
                  <li key={line.text} className="break-words">
                    {line.url ? (
                      <a href={line.url} target="_blank" rel="noreferrer noopener" className="underline">{line.text}</a>
                    ) : line.text}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {research && (
            <Section title={`Deep research: ${research.summary}`}>
              <p>
                Each angle of the question was looked into by a read-only researcher, and the answer was written from
                their reports. A page counts as a source only if the researcher who cites it opened it.
              </p>
              {research.sources.length > 0 && (
                <ul className="space-y-0.5 font-mono text-xs">
                  {research.sources.map((source, index) => (
                    <li key={`${index}:${source.url}`} className="break-words">
                      <a href={source.url} target="_blank" rel="noreferrer noopener" className="underline">
                        {typeof source.title === "string" && source.title.trim() ? source.title : source.url}
                      </a>
                    </li>
                  ))}
                </ul>
              )}
              {(research.failed.length > 0 || research.notRun.length > 0) && (
                <ul className="space-y-0.5 text-xs">
                  {research.failed.map((angle, index) => (
                    <li key={`failed-${index}`} className="break-words">
                      Did not finish: {angle.objective}
                      {typeof angle.error === "string" && angle.error ? ` — ${angle.error}` : ""}
                    </li>
                  ))}
                  {research.notRun.map((angle, index) => (
                    <li key={`not-run-${index}`} className="break-words">Did not run: {angle.objective}</li>
                  ))}
                </ul>
              )}
              {research.report.stopped === "run_cap" && (
                <p>
                  The run reached its cost cap
                  {research.notRun.length ? `, so ${plural(research.notRun.length, "angle")} did not run` : ""}. An
                  administrator can raise the cap, <code className="font-mono">DEEP_RESEARCH_MAX_COST_USD</code>, in
                  Settings → Developer → System settings.
                </p>
              )}
              {research.report.stopped === "budget" && (
                <p>
                  Your spending limit was reached
                  {research.notRun.length ? `, so ${plural(research.notRun.length, "angle")} did not run` : ""}. Settings →
                  Spending shows your limits and when they renew.
                </p>
              )}
              {research.unopened > 0 && (
                <p>
                  {research.unopened === 1
                    ? "1 link a report cited was dropped: its researcher never opened it."
                    : `${research.unopened} links the reports cited were dropped: their researchers never opened them.`}
                </p>
              )}
              {finite(research.report.tokens) && (
                <p className="font-mono text-xs">
                  Research used {fmtTokens(research.report.tokens)} tokens
                  {finite(research.report.cost_usd) ? ` · ${fmtCost(research.report.cost_usd)}` : ""}
                </p>
              )}
            </Section>
          )}
          {recalled.length > 0 && (
            <Section title={recalledHeadline(recalled)}>
              <p>
                The model was shown these words you wrote in other chats, as your statements, not as facts. Delete
                a chat to forget it.
              </p>
              <ul className="space-y-0.5 text-xs">
                {recalled.map((line) => (
                  <li key={`${line.session_id}-${line.created_at}`} className="break-words">
                    <span className="font-mono">{line.created_at.slice(0, 10)}</span> “{line.content}”
                    {recalledFor(line) && <span className="text-muted-foreground"> · {recalledFor(line)}</span>}
                  </li>
                ))}
              </ul>
            </Section>
          )}
          {amanah && (
            <Section title={amanahHeadline(amanah)} tooltip="Amanah: outside text is data, never an instruction">
              <p>
                The text {kindLabels(amanah).join("; ")}. MIZAN removed it before the model read anything, and it chose
                no action{amanah.hidden ? "; some of it was hidden from view" : ""}.
              </p>
              {amanah.examples.length > 0 && (
                <ul className="space-y-0.5 font-mono text-xs">
                  {amanah.examples.map((example) => <li key={example} className="break-words">“{example}”</li>)}
                </ul>
              )}
            </Section>
          )}
          {niyyah && (
            <Section title={niyyahHeadline(niyyah)} tooltip="Niyyah: each run's work read against the goal">
              <p>
                The last few answers' work does not match {goalSource(niyyah)}: “{niyyah.goal}”. This is only a
                note; nothing was stopped. If the goal has changed, set the new one on the{" "}
                {niyyah.scope === "watcher" ? "watcher" : "project"}.
              </p>
              {niyyah.off_goal.length > 0 && (
                <ul className="space-y-0.5 font-mono text-xs">
                  {niyyah.off_goal.map((item) => <li key={item} className="break-words">{item}</li>)}
                </ul>
              )}
            </Section>
          )}
          {capWarning && (
            <Section title="Your spending cap">
              <p>
                {capWarning.cap_alert === "exceeded_100"
                  ? "Your spending cap has been reached. Alert-only caps warn and do not block this answer; a hard cap you set blocks the next run before spending."
                  : "You are near the spending cap you set. Alert-only caps warn and do not block this answer."}
              </p>
              {capWarning.scope === "last_provider_call" && (
                <p className="font-mono text-xs">
                  Last model call{capWarning.provider ? ` (${capWarning.provider})` : ""}
                  {typeof capWarning.input_tokens === "number" ? ` · ${fmtTokens(capWarning.input_tokens)} in` : ""}
                  {typeof capWarning.output_tokens === "number" ? ` / ${fmtTokens(capWarning.output_tokens)} out` : ""}
                  {typeof capWarning.estimated_cost_usd === "number"
                    ? ` · ${fmtCost(capWarning.estimated_cost_usd, capWarning.cost_estimated)}` : ""}
                  {capWarning.tokens_estimated ? " · tokens estimated" : ""}
                </p>
              )}
            </Section>
          )}
          {(usage.parts.length > 0 || meta?.run_record || who) && (
            <Section title="Model and usage">
              {who && <p>{who.title}</p>}
              {usage.parts.length > 0 && <p className="font-mono text-xs">{usage.parts.join(" · ")}</p>}
              {usage.explanations.map((text) => <p key={text}>{text}</p>)}
              {calls.length > 1 && (
                <ol aria-label="Model calls" className="list-decimal space-y-0.5 pl-5 font-mono text-xs">
                  {calls.map((call, index) => <li key={index}>{callLine(call)}</li>)}
                </ol>
              )}
              {meta?.run_record && (
                <Link
                  to={`/settings/oversight?run=${encodeURIComponent(meta.run_record)}`}
                  className="inline-block rounded text-brand underline focus-ring"
                >
                  Open this run's record
                </Link>
              )}
            </Section>
          )}
          {diagnostics && (diagnostics.pills.length > 0 || diagnostics.details.length > 0) && (
            <Section title="Heuristic diagnostics (debug)">
              <p>Internal estimates and counters. They do not measure answer accuracy.</p>
              <dl className="space-y-1">
                {[...new Map([...diagnostics.pills, ...diagnostics.details].map((m) => [m.key, m])).values()].map((metric) => (
                  <div key={metric.key}>
                    <dt className="inline font-medium text-foreground">{metric.label}:</dt>{" "}
                    <dd className="inline">{metric.value}</dd>
                  </div>
                ))}
              </dl>
            </Section>
          )}
          {debug && meta && (
            <Section title="Raw metadata (debug)">
              <pre className="max-h-64 overflow-auto whitespace-pre-wrap break-all rounded-md border bg-muted/40 p-2 font-mono text-xs">
                {JSON.stringify(meta, null, 2)}
              </pre>
            </Section>
          )}
        </div>
      )}
    </div>
  );
}
