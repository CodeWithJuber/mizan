/** The Security page's checklist; the place row names where MIZAN actually runs (#125). */
export interface ChecklistRow {
  label: string;
  ok: boolean;
  info: boolean;
}

export function securityChecklist({ local, signedIn, https }: { local: boolean; signedIn: boolean; https: boolean }): ChecklistRow[] {
  return [
    { label: "Backend running", ok: true, info: false },
    { label: "HTTPS enabled", ok: !local && https, info: false },
    { label: "Authentication configured", ok: signedIn, info: false },
    { label: local ? "Running on this device" : "Running on a remote server", ok: true, info: true },
  ];
}
