/**
 * The two links MIZAN mails: `/login?confirm=1#k=…` confirms an address and
 * `/login?reset=1#k=…` chooses a new password. The page has already taken the code out
 * of the address bar; it is never logged. An expired or used link gets a plain sentence
 * and a way to ask again.
 */
import { useEffect, useRef, useState } from "react";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { PasswordInput } from "../../components/PasswordInput";
import { ApiError } from "../../hooks/useApi";
import { confirmEmail, resetPassword } from "./api";
import { CHANGED_NOTICE } from "./ForgotPassword";
import { PasswordRules } from "./PasswordRules";
import { accountErrorMessage, passwordHints, type MailLink } from "./logic";

const LINK_GONE = "That link has expired or was already used.";

function ConfirmLink({ token, signedIn, onSignIn, onOpenApp }: { token: string; signedIn: boolean; onSignIn: () => void; onOpenApp: (path: string) => void }) {
  const [state, setState] = useState<{ step: "working" } | { step: "done" } | { step: "failed"; message: string }>(() =>
    token ? { step: "working" } : { step: "failed", message: LINK_GONE },
  );
  // A link works once: the confirmation is sent once even if the effect runs twice.
  const sent = useRef(false);

  useEffect(() => {
    if (!token || sent.current) return;
    sent.current = true;
    confirmEmail(token)
      .then(() => setState({ step: "done" }))
      .catch((failure: unknown) => setState({ step: "failed", message: accountErrorMessage(failure, LINK_GONE) }));
  }, [token]);

  return (
    <div className="space-y-4">
      <h1 className="text-xl font-semibold tracking-tight">Confirm your email</h1>
      {state.step === "working" && (
        <output className="flex items-center gap-2 text-sm text-muted-foreground">
          <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> Confirming your address…
        </output>
      )}
      {state.step === "done" && (
        <>
          <p className="text-sm font-medium">Your address is confirmed.</p>
          <p className="text-sm text-muted-foreground">If you forget your password, MIZAN can email you a link to choose a new one.</p>
          <Button className="h-10 w-full" onClick={signedIn ? () => onOpenApp("/") : onSignIn}>Continue</Button>
        </>
      )}
      {state.step === "failed" && (
        <>
          <p role="alert" className="text-sm text-destructive">{state.message}</p>
          <p className="text-sm text-muted-foreground">
            To get a new link, sign in and add your address again under Settings → Account.
          </p>
          <Button className="h-10 w-full" onClick={signedIn ? () => onOpenApp("/settings/account") : onSignIn}>
            {signedIn ? "Open Settings → Account" : "Sign in"}
          </Button>
        </>
      )}
    </div>
  );
}

function ResetLink({ token, minLength, onDone, onAskAgain }: { token: string; minLength: number; onDone: (notice: string) => void; onAskAgain: () => void }) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [gone, setGone] = useState<string | null>(token ? null : LINK_GONE);

  const submit = async () => {
    if (password !== confirm) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await resetPassword(token, password);
      onDone(CHANGED_NOTICE);
    } catch (failure) {
      // 400: the link is spent or old; anything else (a weak password) keeps the form.
      if (failure instanceof ApiError && failure.status === 400) setGone(accountErrorMessage(failure, LINK_GONE));
      else setError(accountErrorMessage(failure, "The password was not changed. Try again."));
    } finally {
      setBusy(false);
    }
  };

  if (gone) {
    return (
      <div className="space-y-4">
        <h1 className="text-xl font-semibold tracking-tight">Choose a new password</h1>
        <p role="alert" className="text-sm text-destructive">{gone}</p>
        <p className="text-sm text-muted-foreground">A reset link works once, for 30 minutes. Ask for a new one, or use a recovery code.</p>
        <Button className="h-10 w-full" onClick={onAskAgain}>Ask for a new link</Button>
      </div>
    );
  }
  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <h1 className="text-xl font-semibold tracking-tight">Choose a new password</h1>
      <div className="space-y-1.5">
        <Label htmlFor="reset-password">New password</Label>
        <PasswordInput id="reset-password" ariaLabel="New password" value={password} onChange={setPassword} autoComplete="new-password" describedBy="reset-rules" />
        <PasswordRules id="reset-rules" hints={passwordHints(password, "", minLength)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="reset-confirm">Confirm new password</Label>
        <PasswordInput id="reset-confirm" ariaLabel="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" className="h-10 w-full" disabled={busy || !password}>
        {busy && <LoaderCircle className="animate-spin" />}
        Save new password
      </Button>
    </form>
  );
}

interface Props {
  link: MailLink;
  signedIn: boolean;
  minLength: number;
  onSignIn: () => void;
  /** The reset worked: every session was signed out, so go to sign-in with this notice. */
  onPasswordChanged: (notice: string) => void;
  onOpenApp: (path: string) => void;
  onAskAgain: () => void;
}

export function MailLinkView({ link, signedIn, minLength, onSignIn, onPasswordChanged, onOpenApp, onAskAgain }: Props) {
  if (link.kind === "confirm") {
    return <ConfirmLink token={link.token} signedIn={signedIn} onSignIn={onSignIn} onOpenApp={onOpenApp} />;
  }
  return <ResetLink token={link.token} minLength={minLength} onDone={onPasswordChanged} onAskAgain={onAskAgain} />;
}
