/**
 * Settings → Account: your name, your password, your recovery codes, your email (when
 * the server can send mail), signing out everywhere, and deleting your account. Every
 * refusal is shown in the server's own words. See docs/accounts.md.
 */
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { confirmDialog } from "@/components/ui/confirm";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PageHeader } from "../app/PageHeader";
import { signIn, signOut, useMe, type Me } from "../app/auth";
import { PasswordInput } from "../components/PasswordInput";
import { SkeletonCard } from "../components/Skeleton";
import { addToast } from "../components/Toast";
import {
  addEmail,
  changePassword,
  deleteAccount,
  newRecoveryCodes,
  removeEmail,
  signOutEverywhere,
  signupInfo,
} from "../features/account/api";
import { PasswordRules } from "../features/account/PasswordRules";
import { RecoveryCodes } from "../features/account/RecoveryCodes";
import {
  accountErrorMessage,
  DEFAULT_MIN_LENGTH,
  DELETE_ERASES,
  DELETE_KEPT,
  DELETE_NOT_ERASED,
  deleteConfirmed,
  looksLikeEmail,
  passwordHints,
} from "../features/account/logic";

function Section({ id, title, description, children }: { id: string; title: string; description: ReactNode; children: ReactNode }) {
  return (
    <section aria-labelledby={`${id}-title`}>
      <Card>
        <CardHeader>
          <h2 id={`${id}-title`} className="text-base font-semibold">{title}</h2>
          <CardDescription>{description}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">{children}</CardContent>
      </Card>
    </section>
  );
}

function Busy({ busy }: { busy: boolean }) {
  return busy ? <LoaderCircle className="animate-spin" aria-hidden="true" /> : null;
}

function PasswordSection({ username, minLength }: { username: string; minLength: number }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  const submit = async () => {
    if (next !== confirm) {
      setError("The new passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    setDone(false);
    try {
      // The server ends every other session and answers with a fresh token for this one.
      signIn(await changePassword(current, next));
      setCurrent("");
      setNext("");
      setConfirm("");
      setDone(true);
    } catch (failure) {
      setError(accountErrorMessage(failure, "The password was not changed. Try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section id="password" title="Password" description="Changing it signs you out everywhere else; this session goes on.">
      <form
        className="max-w-sm space-y-4"
        onSubmit={(event) => {
          event.preventDefault();
          void submit();
        }}
      >
        {/* For password managers: the account this password belongs to. */}
        <input type="text" name="username" autoComplete="username" value={username} readOnly hidden />
        <div className="space-y-1.5">
          <Label htmlFor="current-password">Current password</Label>
          <PasswordInput id="current-password" ariaLabel="Current password" value={current} onChange={setCurrent} autoComplete="current-password" />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="new-password">New password</Label>
          <PasswordInput id="new-password" ariaLabel="New password" value={next} onChange={setNext} autoComplete="new-password" describedBy="new-password-rules" />
          <PasswordRules id="new-password-rules" hints={passwordHints(next, username, minLength)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="confirm-password">Confirm new password</Label>
          <PasswordInput id="confirm-password" ariaLabel="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
        </div>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {done && (
          <output className="block text-sm">Password changed. Your other sessions were signed out; this one goes on.</output>
        )}
        <Button type="submit" disabled={busy || !current || !next || !confirm}>
          <Busy busy={busy} />
          Change password
        </Button>
      </form>
    </Section>
  );
}

function CodesSection({ username }: { username: string }) {
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);

  const close = () => {
    setOpen(false);
    setPassword("");
    setError(null);
    setCodes(null);
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      setCodes(await newRecoveryCodes(password));
      setPassword("");
    } catch (failure) {
      setError(accountErrorMessage(failure, "No new codes were made. Try again."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Section
      id="codes"
      title="Recovery codes"
      description="Eight one-time codes that let you choose a new password if you forget yours. A new set replaces the old one."
    >
      <div>
        <Button variant="outline" onClick={() => setOpen(true)}>Make a new set</Button>
      </div>
      <Dialog
        open={open}
        onOpenChange={(next) => {
          // Once the new codes are on screen, only "Done" (after "I saved them") closes this.
          if (!next && !codes) close();
        }}
      >
        <DialogContent showCloseButton={!codes} className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>New recovery codes</DialogTitle>
            {!codes && (
              <DialogDescription>Your password, to make a new set. The codes you have now stop working at once.</DialogDescription>
            )}
          </DialogHeader>
          {codes ? (
            <RecoveryCodes heading="none" codes={codes} username={username} note="Your old codes stopped working." doneLabel="Done" onDone={close} />
          ) : (
            <form
              className="space-y-4"
              onSubmit={(event) => {
                event.preventDefault();
                void submit();
              }}
            >
              <div className="space-y-1.5">
                <Label htmlFor="codes-password">Your password</Label>
                <PasswordInput id="codes-password" ariaLabel="Your password" value={password} onChange={setPassword} autoComplete="current-password" />
              </div>
              {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
              <DialogFooter>
                <Button type="button" variant="outline" onClick={close}>Cancel</Button>
                <Button type="submit" disabled={busy || !password}>
                  <Busy busy={busy} />
                  Make new codes
                </Button>
              </DialogFooter>
            </form>
          )}
        </DialogContent>
      </Dialog>
    </Section>
  );
}

type EmailState = { kind: "idle" } | { kind: "waiting"; address: string } | { kind: "not-sent" } | { kind: "removed" };

function EmailSection() {
  const [address, setAddress] = useState("");
  const [busy, setBusy] = useState<"add" | "remove" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [state, setState] = useState<EmailState>({ kind: "idle" });

  const add = async () => {
    const trimmed = address.trim();
    if (!looksLikeEmail(trimmed)) {
      setError("Email address: enter one like name@example.com.");
      return;
    }
    setBusy("add");
    setError(null);
    try {
      const sent = await addEmail(trimmed);
      setState(sent ? { kind: "waiting", address: trimmed } : { kind: "not-sent" });
      setAddress("");
    } catch (failure) {
      setError(accountErrorMessage(failure, "The address was not added. Try again."));
    } finally {
      setBusy(null);
    }
  };

  const remove = async () => {
    setBusy("remove");
    setError(null);
    try {
      await removeEmail();
      setState({ kind: "removed" });
    } catch (failure) {
      setError(accountErrorMessage(failure, "The address was not removed. Try again."));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Section
      id="email"
      title="Email"
      description="An address lets you get a link by email to choose a new password. It counts once you open the link we send to it."
    >
      <form
        className="max-w-sm space-y-1.5"
        onSubmit={(event) => {
          event.preventDefault();
          void add();
        }}
      >
        <Label htmlFor="email-address">Email address</Label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input id="email-address" type="email" autoComplete="email" value={address} onChange={(event) => setAddress(event.target.value)} />
          <Button type="submit" variant="outline" disabled={busy !== null || !address.trim()}>
            <Busy busy={busy === "add"} />
            Add address
          </Button>
        </div>
        <p className="text-xs text-muted-foreground">A new address replaces the one you had.</p>
      </form>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <output className="block text-sm empty:hidden">
        {state.kind === "waiting" && <>Waiting for confirmation: we sent a link to {state.address}. Open it within a day.</>}
        {state.kind === "not-sent" && <>The address is saved, but the confirmation email could not be sent. Add it again later.</>}
        {state.kind === "removed" && <>Address removed. A reset link by email is off until you add one again.</>}
      </output>
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="outline" onClick={() => void remove()} disabled={busy !== null}>
          <Busy busy={busy === "remove"} />
          Remove address
        </Button>
        <p className="text-xs text-muted-foreground">Removes the address on your account, if there is one.</p>
      </div>
    </Section>
  );
}

function SignOutSection() {
  const navigate = useNavigate();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    const ok = await confirmDialog({
      title: "Sign out everywhere?",
      description: "Every session of yours ends, on every device, this one too. You sign in again with your password.",
      confirmLabel: "Sign out everywhere",
    });
    if (!ok) return;
    setBusy(true);
    setError(null);
    try {
      await signOutEverywhere();
      signOut();
      navigate("/login", { replace: true });
    } catch (failure) {
      setError(accountErrorMessage(failure, "Not signed out. Try again."));
      setBusy(false);
    }
  };

  return (
    <Section id="sessions" title="Sessions" description="If you signed in on a device you no longer have, end every session at once.">
      <div>
        <Button variant="outline" onClick={() => void run()} disabled={busy}>
          <Busy busy={busy} />
          Sign out everywhere
        </Button>
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </Section>
  );
}

function DeleteSection({ username }: { username: string }) {
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ready = deleteConfirmed(typed, username) && Boolean(password);

  const close = () => {
    setOpen(false);
    setTyped("");
    setPassword("");
    setError(null);
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteAccount(password);
      signOut();
      navigate("/login", { replace: true });
      addToast({ type: "success", title: "Your account is deleted." });
    } catch (failure) {
      // 409 (a run still going, the last administrator) and 503 (a step failed, the
      // account kept) come with a sentence that says what to do.
      setError(accountErrorMessage(failure, "The account was not deleted. Try again."));
      setBusy(false);
    }
  };

  return (
    <Section id="delete" title="Delete your account" description="Erase your chats, files and settings on this server, then the account. Three small records stay, and the dialog says which. It cannot be undone.">
      <div>
        <Button variant="destructive" onClick={() => setOpen(true)}>Delete my account</Button>
      </div>
      <Dialog open={open} onOpenChange={(next) => !next && !busy && close()}>
        <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Delete your account?</DialogTitle>
            <DialogDescription>This erases, from this server:</DialogDescription>
          </DialogHeader>
          <ul className="list-disc space-y-1 ps-5 text-sm">
            {DELETE_ERASES.map((line) => <li key={line}>{line}</li>)}
          </ul>
          <p className="text-sm font-medium">Then the account itself. What stays, and why:</p>
          <ul className="list-disc space-y-2 ps-5 text-sm" aria-label="What stays after deletion">
            {DELETE_KEPT.map((item) => (
              <li key={item.doc}>
                {item.what} <span className="text-muted-foreground">{item.why}</span>
              </li>
            ))}
          </ul>
          <p className="text-sm font-medium">Outside MIZAN's reach:</p>
          <ul className="list-disc space-y-1 ps-5 text-sm text-muted-foreground">
            {DELETE_NOT_ERASED.map((line) => <li key={line}>{line}</li>)}
          </ul>
          <form
            className="space-y-4"
            onSubmit={(event) => {
              event.preventDefault();
              if (ready) void submit();
            }}
          >
            <div className="space-y-1.5">
              <Label htmlFor="delete-username">Type your username to confirm</Label>
              <Input
                id="delete-username"
                autoComplete="off"
                spellCheck={false}
                aria-describedby="delete-username-help"
                value={typed}
                onChange={(event) => setTyped(event.target.value)}
              />
              <p id="delete-username-help" className="text-xs text-muted-foreground">Your username is {username}.</p>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="delete-password">Your password</Label>
              <PasswordInput id="delete-password" ariaLabel="Your password" value={password} onChange={setPassword} autoComplete="current-password" />
            </div>
            {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
            <DialogFooter>
              <Button type="button" variant="outline" onClick={close} disabled={busy}>Cancel</Button>
              {/* On the surface, not the footer's tint: red on the tint falls under 4.5:1. */}
              <Button type="submit" variant="destructive" className="bg-popover" disabled={busy || !ready}>
                <Busy busy={busy} />
                Delete my account
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Section>
  );
}

export default function AccountPage() {
  const me = useMe();
  const info = useQuery({ queryKey: ["signup-info"], queryFn: signupInfo, staleTime: 60_000, retry: 1 });
  // A password change brings a fresh token and so a fresh /me; keep the page standing meanwhile.
  const [known, setKnown] = useState<Me | null>(null);
  if (me.data && me.data !== known) setKnown(me.data);
  const who = me.data ?? known;

  return (
    <div className="page-wrapper">
      <PageHeader sub title="Account" description={who ? `Signed in as ${who.username}` : "Your sign-in, recovery codes and account."} />
      <div className="page-body">
        {!who && me.isError ? (
          <div className="max-w-2xl space-y-2">
            <p role="alert" className="text-sm text-destructive">Your account could not be loaded.</p>
            <Button variant="outline" onClick={() => void me.refetch()}>Try again</Button>
          </div>
        ) : !who ? (
          <div className="max-w-2xl" aria-busy="true">
            <SkeletonCard count={3} />
          </div>
        ) : (
          <div className="max-w-2xl space-y-6">
            <PasswordSection username={who.username} minLength={info.data?.minLength ?? DEFAULT_MIN_LENGTH} />
            <CodesSection username={who.username} />
            {info.data?.email && <EmailSection />}
            {info.isError && (
              <p className="text-sm text-muted-foreground">
                Could not check whether this server can send email.{" "}
                <button
                  type="button"
                  className="min-h-6 rounded-sm font-medium text-brand underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
                  onClick={() => void info.refetch()}
                >
                  Try again
                </button>
              </p>
            )}
            <SignOutSection />
            <DeleteSection username={who.username} />
          </div>
        )}
      </div>
    </div>
  );
}
