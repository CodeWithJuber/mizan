/**
 * Verifier demo (/verifier): one deterministic, offline verification run.
 * ADHD-first: one next action (Run verification), the verdict first, then
 * claims with honesty tags, evidence, morphology and the chain status.
 * The generator and verifier are different actors; the server enforces it.
 */
import { useState } from "react";
import { useApi } from "../hooks/useApi";
import { Button } from "../components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "../components/ui/card";
import { Input } from "../components/ui/input";
import { Label } from "../components/ui/label";
import { Textarea } from "../components/ui/textarea";

interface DemoClaim {
  claim_id: string;
  text: string;
  tag: string;
  verdict: { status: string; reason: string } | null;
}

interface DemoEvidence {
  source_kind: string;
  source_ref: string;
  edition: string;
  excerpt: string;
  excerpt_hash: string;
  stance: string;
}

interface DemoBundle {
  run_id: string;
  overall_verdict: string;
  chain_head: string;
  verify: { ok: boolean; checked: number };
  claims: DemoClaim[];
  evidence: DemoEvidence[];
  morphology: {
    word: string;
    root: string | null;
    root_provenance?: string;
    pattern: string | null;
    pattern_provenance?: string;
    tag?: string;
    blocker?: string;
  } | null;
  checkpoints: { step_kind: string }[];
}

const TAG_LABEL: Record<string, string> = {
  verified: "✅ verified",
  "from-earlier": "📋 from-earlier",
  "could-not-verify": "❌ could-not-verify",
};

const VERDICT_LABEL: Record<string, string> = {
  supported: "Supported",
  contradicted: "Contradicted",
  insufficient_evidence: "Could not verify",
};

export default function VerifierDemoPage() {
  const api = useApi();
  const [question, setQuestion] = useState("Is 2:255 Ayat al-Kursi?");
  const [answer, setAnswer] = useState("Yes, 2:255 is Ayat al-Kursi.");
  const [claim, setClaim] = useState("2:255 is Ayat al-Kursi.");
  const [excerpt, setExcerpt] = useState("اللَّهُ لَا إِلَٰهَ إِلَّا هُوَ الْحَيُّ الْقَيُّومُ");
  const [sourceRef, setSourceRef] = useState("2:255");
  const [edition, setEdition] = useState("uthmani-v1.1");
  const [word, setWord] = useState("كتب");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState("");
  const [bundle, setBundle] = useState<DemoBundle | null>(null);

  async function run() {
    setRunning(true);
    setError("");
    try {
      const result = (await api.post("/verifier/demo/run", {
        question,
        answer_text: answer,
        generator_actor_id: "demo-generator",
        verifier_actor_id: "demo-verifier",
        min_supporting: 1,
        morphology_word: word.trim() || undefined,
        evidence: [
          {
            claim_index: 0,
            source_kind: "quran",
            source_ref: sourceRef,
            edition,
            excerpt,
            stance: "supports",
          },
        ],
        claims: [
          {
            text: claim,
            tag: "verified",
            epistemic_label: "verified-transmission",
            source_refs: [{ kind: "quran", ref: sourceRef, edition }],
          },
        ],
      })) as unknown as DemoBundle;
      setBundle(result);
    } catch (err) {
      setBundle(null);
      setError(
        err instanceof Error
          ? `${err.message} — fix the field above and run again.`
          : "The run could not be completed — check the fields and run again.",
      );
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="page-body">
      <header className="space-y-1">
        <h1 className="text-lg font-semibold">Verifier demo</h1>
        <p className="page-description text-sm text-muted-foreground">
          One answer, checked claim by claim against pinned evidence. The
          generator never grades itself, and every step lands in a
          tamper-evident trail you can inspect.
        </p>
      </header>

      <Card>
        <CardHeader>
          <CardTitle className="text-base">Next action: run the check</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="demo-question">Question</Label>
            <Input id="demo-question" dir="auto" value={question} onChange={(e) => setQuestion(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="demo-answer">Answer</Label>
            <Textarea id="demo-answer" dir="auto" value={answer} onChange={(e) => setAnswer(e.target.value)} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="demo-claim">Claim to verify</Label>
            <Input id="demo-claim" dir="auto" value={claim} onChange={(e) => setClaim(e.target.value)} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="demo-ref">Source reference</Label>
              <Input id="demo-ref" value={sourceRef} onChange={(e) => setSourceRef(e.target.value)} />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="demo-edition">Edition (pinned)</Label>
              <Input id="demo-edition" value={edition} onChange={(e) => setEdition(e.target.value)} />
            </div>
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="demo-excerpt">Evidence excerpt</Label>
            <Textarea
              id="demo-excerpt"
              dir="rtl"
              className="font-arabic"
              value={excerpt}
              onChange={(e) => setExcerpt(e.target.value)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="demo-word">Arabic word for morphology (optional)</Label>
            <Input
              id="demo-word"
              dir="rtl"
              className="font-arabic"
              value={word}
              onChange={(e) => setWord(e.target.value)}
            />
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <Button onClick={run} disabled={running} aria-busy={running}>
              {running ? "Verifying…" : "Run verification"}
            </Button>
            {running && (
              <output className="text-sm text-muted-foreground">
                Verifying — checking each claim against its pinned evidence.
              </output>
            )}
          </div>
        </CardContent>
      </Card>

      {error && (
        <div role="alert" className="rounded-lg border border-destructive/60 p-4 text-sm text-foreground">
          {error}
        </div>
      )}

      {!bundle && !error && (
        <p className="text-sm text-muted-foreground">
          Nothing verified yet. The demo is prefilled — press Run verification
          and the verdict, claims, evidence and chain status will appear here.
        </p>
      )}

      {bundle && (
        <section aria-live="polite" className="space-y-4">
          <Card>
            <CardContent className="space-y-2 pt-4">
              <p className="text-xl font-semibold">
                {VERDICT_LABEL[bundle.overall_verdict] ?? bundle.overall_verdict}
              </p>
              <p className="text-sm text-muted-foreground">
                {bundle.verify.ok
                  ? `Chain verified — ${bundle.verify.checked} checkpoints, head ${bundle.chain_head.slice(0, 19)}…`
                  : "Chain verification failed — do not trust this trail."}
              </p>
              <p className="text-sm text-muted-foreground">
                Trail: {bundle.checkpoints.map((cp) => cp.step_kind).join(" → ")}
              </p>
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Claims</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {bundle.claims.map((c) => (
                <div key={c.claim_id} className="space-y-1">
                  <p className="text-sm">
                    <span className="font-medium">{TAG_LABEL[c.tag] ?? c.tag}</span>{" "}
                    <span dir="auto">{c.text}</span>
                  </p>
                  <p className="text-sm text-muted-foreground">
                    Verdict: {c.verdict?.status ?? "none"}
                    {c.verdict?.reason ? ` — ${c.verdict.reason}` : ""}
                  </p>
                </div>
              ))}
            </CardContent>
          </Card>

          <Card>
            <CardHeader>
              <CardTitle className="text-base">Evidence</CardTitle>
            </CardHeader>
            <CardContent className="space-y-3">
              {bundle.evidence.map((e) => (
                <div key={e.excerpt_hash} className="space-y-1">
                  <p className="text-sm font-medium">
                    {e.source_kind}:{e.source_ref} · {e.edition} · {e.stance}
                  </p>
                  <p dir="rtl" className="font-arabic text-base">{e.excerpt}</p>
                  <p className="text-xs text-muted-foreground">
                    excerpt hash {e.excerpt_hash.slice(0, 19)}…
                  </p>
                </div>
              ))}
              {bundle.morphology && (
                <p className="text-sm text-muted-foreground">
                  Morphology:{" "}
                  <span dir="rtl" className="font-arabic">{bundle.morphology.word}</span>
                  {bundle.morphology.root ? (
                    <>
                      {" — root "}
                      <span dir="rtl" className="font-arabic">{bundle.morphology.root}</span>
                      {` (${bundle.morphology.root_provenance}), pattern ${bundle.morphology.pattern} (${bundle.morphology.pattern_provenance})`}
                    </>
                  ) : (
                    ` — ❌ could-not-verify${bundle.morphology.blocker ? `: ${bundle.morphology.blocker}` : ""}`
                  )}
                </p>
              )}
            </CardContent>
          </Card>
        </section>
      )}
    </div>
  );
}
