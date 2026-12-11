/**
 * Where a signed-out visit lands: sign in, create an account (the server's mode decides
 * whether that is open, needs an invite code, or is closed), get back in with a recovery
 * code or an emailed link, and the two links MIZAN mails (`?confirm=1#k=…`,
 * `?reset=1#k=…`). See docs/accounts.md.
 */
import { useEffect, useState } from "react";
import { Navigate, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { PasswordInput } from "../components/PasswordInput";
import { ApiError, useApi } from "../hooks/useApi";
import { signIn, signOut, useAuth } from "../app/auth";
import { signupInfo, type Registered } from "../features/account/api";
import { ForgotPassword, type ForgotWay } from "../features/account/ForgotPassword";
import { MailLinkView } from "../features/account/MailLinkView";
import { RecoveryCodes } from "../features/account/RecoveryCodes";
import { SignUpForm } from "../features/account/SignUpForm";
import { DEFAULT_MIN_LENGTH, readMailLink, withoutLinkToken, type MailLink, type SignupInfo } from "../features/account/logic";

type View =
  | { name: "signin" }
  | { name: "signup" }
  | { name: "codes"; account: Registered; emailAsked: boolean }
  | { name: "forgot"; way: ForgotWay }
  | { name: "link"; link: MailLink };

const SIGNUP_CLOSED = "Sign-up is closed on this server. Ask an administrator for an account.";

function friendly(error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return "Wrong username or password.";
    if (error.status === 429) return "Too many attempts. Wait a minute and try again.";
    if (error.message && !error.message.startsWith("Request failed")) return error.message;
  }
  const message = error instanceof Error ? error.message : "";
  if (/failed to fetch|networkerror|load failed/i.test(message)) return "Can't reach the server. Check your connection and try again.";
  return "Sign in failed. Try again.";
}

function codesNote(account: Registered, emailAsked: boolean): string | undefined {
  if (account.emailPending) return "We sent a link to confirm your address. Open it within a day; until then, these codes are your only way back in.";
  if (emailAsked) return "The confirmation email could not be sent. Add your address again later under Settings → Account.";
  return undefined;
}

function SignInForm({ onForgot }: { onForgot: () => void }) {
  const api = useApi();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const data = (await api.post("/auth/login", { username, password })) as { token?: string; error?: string };
      if (data.token) signIn(data.token);
      else setError(data.error || "Sign in failed. Try again.");
    } catch (failure) {
      setError(friendly(failure));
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
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="password">Password</Label>
          <button
            type="button"
            className="min-h-6 rounded-sm text-sm font-medium text-brand underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none"
            onClick={onForgot}
          >
            Forgot password?
          </button>
        </div>
        <PasswordInput id="password" ariaLabel="Password" value={password} onChange={setPassword} autoComplete="current-password" />
      </div>
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      <Button type="submit" className="h-10 w-full" disabled={busy || !username || !password}>
        {busy && <LoaderCircle className="animate-spin" />}
        Sign in
      </Button>
    </form>
  );
}

export default function LoginPage() {
  const token = useAuth((state) => state.token);
  const expired = useAuth((state) => state.expired);
  const location = useLocation();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const next = params.get("next");
  const target = next && next.startsWith("/") && !next.startsWith("//") ? next : "/";
  // A link from mail is read once, before anything else renders.
  const [view, setView] = useState<View>(() => {
    const link = readMailLink(location.search, location.hash);
    return link ? { name: "link", link } : { name: "signin" };
  });
  const [notice, setNotice] = useState<string | null>(null);
  const info = useQuery({ queryKey: ["signup-info"], queryFn: signupInfo, staleTime: 60_000, retry: 1 });
  const minLength = info.data?.minLength ?? DEFAULT_MIN_LENGTH;
  const mail = info.data?.email ?? false;

  // The code in a mail link leaves the address bar (and so the history) as soon as it is
  // read; it is never logged.
  useEffect(() => {
    if (readMailLink(location.search, location.hash)) {
      navigate({ pathname: location.pathname, search: withoutLinkToken(location.search), hash: "" }, { replace: true });
    }
  }, [location.pathname, location.search, location.hash, navigate]);

  // A mail link is honoured even when signed in; every other view gives way to the app.
  if (token && view.name !== "link") return <Navigate to={target} replace />;

  const show = (nextView: View, message: string | null = null) => {
    setNotice(message);
    setView(nextView);
  };

  const heading =
    view.name === "signup" ? "Create your MIZAN account" : view.name === "forgot" ? "Get back into your account" : view.name === "signin" ? "Sign in to MIZAN" : null;

  return (
    <main className="flex min-h-dvh items-center justify-center bg-background px-4 py-10">
      <div className="w-full max-w-sm">
        <div className="mb-8 text-center">
          <div className="font-arabic text-5xl leading-none text-brand" aria-hidden="true">ميزان</div>
          {heading && <h1 className="mt-3 text-xl font-semibold tracking-tight">{heading}</h1>}
          {expired && view.name === "signin" && !notice && (
            <p className="mt-2 text-sm text-muted-foreground">Your session ended. Sign in again to continue.</p>
          )}
        </div>
        <div className="space-y-4 rounded-xl border bg-card p-5 shadow-xs">
          {notice && (
            <output className="block rounded-lg bg-muted p-3 text-sm">{notice}</output>
          )}
          {view.name === "signin" && <SignInForm onForgot={() => show({ name: "forgot", way: "code" })} />}
          {view.name === "signup" && info.data && (
            <SignUpForm info={info.data} onCreated={(account, emailAsked) => show({ name: "codes", account, emailAsked })} />
          )}
          {view.name === "codes" && (
            <RecoveryCodes
              heading="h1"
              codes={view.account.codes}
              username={view.account.username}
              note={codesNote(view.account, view.emailAsked)}
              doneLabel="Continue"
              // Signed in only now: leaving before the codes are saved keeps nothing half-done.
              onDone={() => signIn(view.account.token)}
            />
          )}
          {view.name === "forgot" && (
            <>
              {info.isPending ? (
                <p className="flex items-center gap-2 text-sm text-muted-foreground">
                  <LoaderCircle className="size-4 animate-spin" aria-hidden="true" /> Loading…
                </p>
              ) : (
                <ForgotPassword mail={mail} minLength={minLength} way={view.way} onDone={(message) => show({ name: "signin" }, message)} />
              )}
            </>
          )}
          {view.name === "link" && (
            <MailLinkView
              link={view.link}
              signedIn={Boolean(token)}
              minLength={minLength}
              onSignIn={() => show({ name: "signin" })}
              onPasswordChanged={(message) => {
                // The reset signed out every session, this browser's too.
                if (token) signOut();
                show({ name: "signin" }, message);
              }}
              onOpenApp={(path) => navigate(path, { replace: true })}
              // Signed in, the password is changed on the Account page instead.
              onAskAgain={() => (token ? navigate("/settings/account", { replace: true }) : show({ name: "forgot", way: "email" }))}
            />
          )}
        </div>
        {(view.name === "signin" || view.name === "signup" || view.name === "forgot") && (
          <SignupLine view={view.name} info={info} onSwitch={(name) => show(name === "signup" ? { name: "signup" } : { name: "signin" })} />
        )}
      </div>
    </main>
  );
}

function SignupLine({
  view,
  info,
  onSwitch,
}: {
  view: "signin" | "signup" | "forgot";
  info: UseQueryResult<SignupInfo>;
  onSwitch: (name: "signin" | "signup") => void;
}) {
  const link = "min-h-6 rounded-sm font-medium text-brand underline-offset-4 hover:underline focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none";
  if (view !== "signin") {
    return (
      <p className="mt-4 text-center text-sm text-muted-foreground">
        {view === "signup" ? "Already have an account?" : "Remembered it?"}{" "}
        <button type="button" className={link} onClick={() => onSwitch("signin")}>Sign in</button>
      </p>
    );
  }
  if (info.isPending) return <p className="mt-4 text-center text-sm text-muted-foreground">Checking whether sign-up is open…</p>;
  if (info.isError || !info.data) {
    return (
      <p className="mt-4 text-center text-sm text-muted-foreground">
        Could not check whether sign-up is open.{" "}
        <button type="button" className={link} onClick={() => void info.refetch()}>Try again</button>
      </p>
    );
  }
  if (info.data.mode === "closed") return <p className="mt-4 text-center text-sm text-muted-foreground">{SIGNUP_CLOSED}</p>;
  return (
    <p className="mt-4 text-center text-sm text-muted-foreground">
      New here?{" "}
      <button type="button" className={link} onClick={() => onSwitch("signup")}>Create an account</button>
    </p>
  );
}
