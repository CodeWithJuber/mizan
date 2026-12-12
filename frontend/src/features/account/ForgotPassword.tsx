/**
 * Getting back in: a recovery code, or (when the server can send mail) a reset link by
 * email. The answers never say whether a name or an address exists: a refusal is the
 * server's own sentence, and a sent link reads the same for every address.
 */
import { useState } from "react";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { PasswordInput } from "../../components/PasswordInput";
import { forgot, recover } from "./api";
import { PasswordRules } from "./PasswordRules";
import { accountErrorMessage, passwordHints } from "./logic";

export const CHANGED_NOTICE =
  "Your password is changed, and every session of yours was signed out. Sign in with your new password.";
const LINK_ON_ITS_WAY = "If that address is confirmed on an account, a link is on its way. It works for 30 minutes.";

export type ForgotWay = "code" | "email";

function ByCode({ minLength, onDone }: { minLength: number; onDone: (notice: string) => void }) {
  const [username, setUsername] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    if (password !== confirm) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await recover(username.trim(), code.trim(), password);
      onDone(CHANGED_NOTICE);
    } catch (failure) {
      setError(accountErrorMessage(failure, "That did not work. Try again."));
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
        <Label htmlFor="recover-username">Username</Label>
        <Input id="recover-username" autoComplete="username" required value={username} onChange={(event) => setUsername(event.target.value)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="recover-code">Recovery code</Label>
        <Input
          id="recover-code"
          autoComplete="one-time-code"
          spellCheck={false}
          required
          value={code}
          onChange={(event) => setCode(event.target.value)}
          aria-describedby="recover-code-help"
        />
        <p id="recover-code-help" className="text-xs text-muted-foreground">One of the eight codes you saved when you signed up. Each works once.</p>
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="recover-password">New password</Label>
        <PasswordInput id="recover-password" ariaLabel="New password" value={password} onChange={setPassword} autoComplete="new-password" describedBy="recover-rules" />
        <PasswordRules id="recover-rules" hints={passwordHints(password, username, minLength)} />
      </div>
      <div className="space-y-1.5">
        <Label htmlFor="recover-confirm">Confirm new password</Label>
        <PasswordInput id="recover-confirm" ariaLabel="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" className="h-10 w-full" disabled={busy || !username.trim() || !code.trim() || !password}>
        {busy && <LoaderCircle className="animate-spin" />}
        Choose new password
      </Button>
    </form>
  );
}

function ByEmail() {
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [sent, setSent] = useState(false);

  const submit = async () => {
    setBusy(true);
    setError(null);
    setSent(false);
    try {
      await forgot(address.trim());
      setSent(true);
    } catch (failure) {
      setError(accountErrorMessage(failure, "The link could not be sent. Try again."));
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
        <Label htmlFor="forgot-address">Email address</Label>
        <Input
          id="forgot-address"
          type="email"
          autoComplete="email"
          required
          value={address}
          onChange={(event) => setAddress(event.target.value)}
          aria-describedby="forgot-address-help"
        />
        <p id="forgot-address-help" className="text-xs text-muted-foreground">The address you confirmed for your account.</p>
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {sent && <output className="block rounded-lg bg-muted p-3 text-sm">{LINK_ON_ITS_WAY}</output>}
      <Button type="submit" className="h-10 w-full" disabled={busy || !address.trim()}>
        {busy && <LoaderCircle className="animate-spin" />}
        Send link
      </Button>
    </form>
  );
}

interface Props {
  /** The server can send mail: offer the link by email beside the codes. */
  mail: boolean;
  minLength: number;
  way?: ForgotWay;
  onDone: (notice: string) => void;
}

export function ForgotPassword({ mail, minLength, way = "code", onDone }: Props) {
  const [tab, setTab] = useState<ForgotWay>(mail ? way : "code");
  if (!mail) {
    return (
      <div className="space-y-4">
        <ByCode minLength={minLength} onDone={onDone} />
        <p className="text-xs text-muted-foreground">Lost your codes too? Ask an administrator of this server.</p>
      </div>
    );
  }
  return (
    <Tabs value={tab} onValueChange={(value) => setTab(value as ForgotWay)} className="gap-4">
      <TabsList className="w-full">
        <TabsTrigger value="code">Use a recovery code</TabsTrigger>
        <TabsTrigger value="email">Email me a link</TabsTrigger>
      </TabsList>
      <TabsContent value="code">
        <ByCode minLength={minLength} onDone={onDone} />
      </TabsContent>
      <TabsContent value="email">
        <ByEmail />
      </TabsContent>
    </Tabs>
  );
}
