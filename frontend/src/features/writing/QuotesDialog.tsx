/**
 * Before a Word or PDF export: passages given under a Quran or hadith reference that differ
 * from MIZAN's source. The export keeps the person's own words; here each difference is
 * listed with the source's text and the person chooses to replace it. Nothing is changed
 * unless they press Replace.
 */
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import type { AlteredQuote } from "./quotes";

export function QuotesDialog({ altered, onReplace, onExport, onClose }: {
  altered: AlteredQuote[];
  onReplace: (quote: AlteredQuote) => void;
  onExport: () => void;
  onClose: () => void;
}) {
  return (
    <Dialog open onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[85vh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{altered.length === 1 ? "A quotation differs from the source" : `${altered.length} quotations differ from the source`}</DialogTitle>
          <DialogDescription>
            These passages are given under a Quran or hadith reference but do not match MIZAN's source. Your words are never
            changed unless you press Replace.
          </DialogDescription>
        </DialogHeader>
        <ul className="space-y-4">
          {altered.map((quote) => (
            <li key={`${quote.reference}-${quote.lines.join(",")}`} className="space-y-2 rounded-md border border-border p-3">
              <p className="text-sm font-medium">{quote.reference}</p>
              <div>
                <p className="text-xs text-muted-foreground">Your words</p>
                <p dir="auto" className="whitespace-pre-wrap text-sm">{quote.given}</p>
              </div>
              <div>
                <p className="text-xs text-muted-foreground">The source</p>
                <p dir="auto" className="whitespace-pre-wrap text-sm">{quote.source}</p>
              </div>
              <Button size="sm" variant="outline" onClick={() => onReplace(quote)}>Replace with the source</Button>
            </li>
          ))}
        </ul>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>Cancel</Button>
          <Button onClick={onExport}>{altered.length ? "Export as it is" : "Export"}</Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
