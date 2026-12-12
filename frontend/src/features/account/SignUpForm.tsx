/** Sign-up as the server's mode allows (open, or with an invite code), then the codes. */
import { useState } from "react";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PasswordInput } from "../../components/PasswordInput";
import { ApiError } from "../../hooks/useApi";
import { register, type Registered } from "./api";
import { PasswordRules } from "./PasswordRules";
import { accountErrorMessage, looksLikeEmail, passwordHints, type SignupInfo } from "./logic";

function signUpError(error: unknown): string {
  if (error instanceof ApiError && error.status === 409) return "That username is taken.";
  return accountErrorMessage(error, "The account could not be created. Try again.");
}

export function SignUpForm({ info, onCreated }: { info: SignupInfo; onCreated: (account: Registered, emailAsked: boolean) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [invite, setInvite] = useState("");
  const [email, setEmail] = useState("");
  const [adult, setAdult] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hints = passwordHints(password, username, info.minLength);

  const submit = async () => {
    if (password !== confirm) {
      setError("The passwords do not match.");
      return;
    }
    if (email.trim() && !looksLikeEmail(email)) {
      setError("Enter an email address like name@example.com, or leave it empty.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const account = await register({
        username,
        password,
        age_16_or_older: adult,
        ...(info.mode === "invite" ? { invite: invite.trim() } : {}),
        ...(info.email && email.trim() ? { email: email.trim() } : {}),
      });
      onCreated(account, Boolean(info.email && email.trim()));
    } catch (failure) {
      setError(signUpError(failure));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-4"
      onSubmit={(event) => {
        event.preventDefault();
        void submit();
      }}
    >
      <div className="space-y-1.5">
        <Label htmlFor="username">Username</Label>
        <Input id="username" autoComplete="username" autoFocus required value={username} onChange={(event) => setUsername(event.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="password">Password</Label>
        <PasswordInput id="password" ariaLabel="Password" value={password} onChange={setPassword} autoComplete="new-password" describedBy="signup-rules" />
        <PasswordRules id="signup-rules" hints={hints} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="confirm">Confirm password</Label>
        <PasswordInput id="confirm" ariaLabel="Confirm password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
      </div>
      {info.mode === "invite" && (
        <div className="space-y-1.5">
          <Label htmlFor="invite">Invite code</Label>
          <Input id="invite" required autoComplete="off" spellCheck={false} value={invite} onChange={(event) => setInvite(event.target.value)} aria-describedby="invite-help" />
          <p id="invite-help" className="text-xs text-muted-foreground">Sign-up on this server needs an invite from an administrator.</p>
        </div>
      )}
      {info.email && (
        <div className="space-y-1.5">
          <Label htmlFor="email">Email (optional)</Label>
          <Input id="email" type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} aria-describedby="email-help" />
          <p id="email-help" className="text-xs text-muted-foreground">
            Only to send you a link if you forget your password. It counts once you open the link we send.
          </p>
        </div>
      )}
      <div className="space-y-2">
        <label htmlFor="adult" className="flex min-h-6 items-start gap-2 text-sm">
          <input
            id="adult"
            type="checkbox"
            required
            checked={adult}
            onChange={(event) => setAdult(event.target.checked)}
            className="mt-0.5 size-4 accent-primary"
          />
          <span>I am 16 or older</span>
        </label>
        <p className="text-xs text-muted-foreground">
          MIZAN learns from your chats to help you. You can see all it keeps, and switch learning off, under Library → Memory.
          Your words train no model unless you allow it there.
        </p>
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" className="h-10 w-full" disabled={busy || !username || !password || !adult}>
        {busy && <LoaderCircle className="animate-spin" />}
        Create account
      </Button>
    </form>
  );
}
