import type { LisanUsage } from "../../types";

export interface WhoAnswered {
  label: string;
  title: string;
}

/** Who did the work behind an answer, in a person's words (docs/teacher-calls.md): MIZAN
 *  on its own, a smaller model, or the agent's own model called in after a smaller one.
 *  Null when the agent's own model simply answered: the model chip already names it. */
export function whoAnswered(lisan: LisanUsage | undefined): WhoAnswered | null {
  if (!lisan || typeof lisan !== "object") return null;
  if (lisan.zero_call === true) {
    return { label: "MIZAN alone", title: "MIZAN answered on its own: no language model was called." };
  }
  const student = lisan.student;
  if (!student || typeof student.model !== "string" || !student.model) return null;
  if (typeof student.teacher === "string" && student.teacher) {
    const why = student.passed === false ? "its work failed MIZAN's checks" : "it did not finish the work";
    return {
      label: `Teacher called · ${student.teacher}`,
      title: `${student.model}, a smaller model, tried first, but ${why}, so ${student.teacher} took over.`,
    };
  }
  const checked = student.passed === true ? "and passed MIZAN's checks" : "and MIZAN had nothing to check";
  return { label: `Small model · ${student.model}`, title: `${student.model}, a smaller model, did the work ${checked}.` };
}
