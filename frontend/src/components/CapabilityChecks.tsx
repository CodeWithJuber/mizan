/**
 * The AGI test's capability block: MIZAN's own gates checked without a model
 * (backend/imtihan/capability.py). A pass/fail/skipped list with each check's reason;
 * it is MIZAN's alone and stays off the index and the faculty profile.
 */

import type { CapabilityResult } from "../utils/imtihan.ts";
import { Badge } from "./ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "./ui/card";

export function CapabilityChecks({ result }: { result?: CapabilityResult }) {
  if (!result) return null;
  const failed = result.total - result.passed;
  const skipped = result.skipped ?? 0;
  return (
    <Card size="sm">
      <CardHeader>
        <CardTitle>Capability checks</CardTitle>
        <CardDescription>
          MIZAN's own gates, checked without a model. MIZAN only, not part of the index.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
        {result.total === 0 ? (
          <p className="text-sm text-muted-foreground">
            This run holds no capability checks. Run the test again to check the gates.
          </p>
        ) : (
          <>
            <p className="text-sm" aria-live="polite">
              {result.passed}/{result.total} passed
              {failed > 0 ? `, ${failed} failed` : ""}
              {skipped > 0 ? `, ${skipped} skipped` : ""}
            </p>
            <ul className="divide-y divide-border">
              {result.checks.map((check) => (
                <li key={check.id} className="flex items-start gap-3 py-2 text-sm">
                  <Badge variant="outline" className="mt-0.5 w-18">
                    <span
                      aria-hidden="true"
                      className={`size-1.5 rounded-full ${
                        check.skipped ? "bg-muted-foreground" : check.passed ? "bg-success" : "bg-destructive"
                      }`}
                    />
                    {check.skipped ? "Skipped" : check.passed ? "Pass" : "Fail"}
                  </Badge>
                  <span className="min-w-0">
                    <span className="block font-medium">{check.name}</span>
                    <span className="block text-xs text-muted-foreground">{check.reason}</span>
                  </span>
                </li>
              ))}
            </ul>
          </>
        )}
      </CardContent>
    </Card>
  );
}
