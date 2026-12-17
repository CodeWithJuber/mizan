/**
 * Deterministic contrast check (DESIGN.md accessibility baseline): the token
 * pairs the touched pages actually put text on, computed from index.css.
 * OKLCH -> linear sRGB -> WCAG relative luminance; no browser needed.
 */
import { describe, expect, it } from "vitest";
// No @types/node in this package; vitest itself runs on node.
// @ts-expect-error node builtin, untyped here
import { readFileSync } from "node:fs";

// @ts-expect-error process is a node global, untyped here
const css: string = readFileSync(`${process.cwd()}/src/index.css`, "utf8");

type Oklch = [number, number, number];

function tokens(block: string): Record<string, Oklch> {
  const body = css.match(new RegExp(`${block}\\s*\\{([\\s\\S]*?)\\n\\}`))?.[1] ?? "";
  const out: Record<string, Oklch> = {};
  for (const m of body.matchAll(/(--[\w-]+):\s*oklch\(([\d.]+) ([\d.]+) ([\d.]+)/g)) {
    out[m[1]] = [Number(m[2]), Number(m[3]), Number(m[4])];
  }
  return out;
}

function luminance([l, c, h]: Oklch): number {
  const a = c * Math.cos((h * Math.PI) / 180);
  const b = c * Math.sin((h * Math.PI) / 180);
  const lms = [
    (l + 0.3963377774 * a + 0.2158037573 * b) ** 3,
    (l - 0.1055613458 * a - 0.0638541728 * b) ** 3,
    (l - 0.0894841775 * a - 1.291485548 * b) ** 3,
  ];
  const r = 4.0767416621 * lms[0] - 3.3077115913 * lms[1] + 0.2309699292 * lms[2];
  const g = -1.2684380046 * lms[0] + 2.6097574011 * lms[1] - 0.3413193965 * lms[2];
  const bl = -0.0041960863 * lms[0] - 0.7034186147 * lms[1] + 1.707614701 * lms[2];
  return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
}

function ratio(fg: Oklch, bg: Oklch): number {
  const [hi, lo] = [luminance(fg), luminance(bg)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

// Normal-size text pairs used by the sidebar, Verifier and Daftar pages.
const PAIRS: [string, string][] = [
  ["--foreground", "--background"],
  ["--muted-foreground", "--background"],
  ["--muted-foreground", "--card"],
  ["--brand", "--background"],
  ["--brand", "--card"],
  ["--primary-foreground", "--primary"],
  ["--destructive", "--background"],
  ["--sidebar-foreground", "--sidebar"],
  ["--success", "--card"],
  ["--info", "--card"],
];

describe("token contrast (WCAG AA, normal text >= 4.5:1)", () => {
  for (const [theme, block] of [["light", ":root"], ["dark", "\\.dark"]] as const) {
    it(`${theme}: every touched text pair passes`, () => {
      const t = tokens(block);
      for (const [fg, bg] of PAIRS) {
        expect(t[fg], `${fg} missing in ${theme}`).toBeTruthy();
        expect(t[bg], `${bg} missing in ${theme}`).toBeTruthy();
        expect(ratio(t[fg], t[bg]), `${theme} ${fg} on ${bg}`).toBeGreaterThanOrEqual(4.5);
      }
    });
  }
});
