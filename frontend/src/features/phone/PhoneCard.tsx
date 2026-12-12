/**
 * Bab's phone channel on the Channels page: the way to Settings → Phone, where a
 * person links their phone and sees every text and call with its cost.
 */
import { Link } from "react-router-dom";

export function PhoneCard() {
  return (
    <div className="card p-4 text-sm">
      <div className="font-medium text-foreground">Phone: texts and calls</div>
      <p className="mt-1 text-muted-foreground">
        Link your phone to text MIZAN, set the name your texts and calls carry, add contacts, and see every text and
        call MIZAN made for you with its cost.
      </p>
      <Link to="/settings/phone" className="mt-2 inline-flex min-h-6 items-center text-brand underline-offset-4 hover:underline">
        Open phone settings
      </Link>
    </div>
  );
}
