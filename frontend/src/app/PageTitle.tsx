/**
 * A page's plain heading with MIZAN's own name for it beside it, muted:
 * "Memory · Daftar". The plain word says what the page is; the name is the one
 * the code and the docs use.
 */
import type { ReactNode } from "react";
import { cn } from "@/lib/utils";

interface Props {
  children: ReactNode;
  /** MIZAN's name for the page (transliterated), shown muted after a dot. */
  term?: string;
  /** `h1` for a page that is not inside a section (Library, Automations, Agents). */
  as?: "h1" | "h2";
  className?: string;
}

export function PageTitle({ children, term, as: Tag = "h2", className }: Props) {
  return (
    <Tag className={cn("text-base font-semibold text-foreground", className)}>
      {children}
      {term && (
        <>
          {" "}
          <span className="font-normal text-muted-foreground">· {term}</span>
        </>
      )}
    </Tag>
  );
}
