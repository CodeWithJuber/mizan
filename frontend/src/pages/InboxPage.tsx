/**
 * Inbox (docs/inbox.md): each person's own mail. MIZAN reads it read-only, sorts it by
 * its own classifier, and on the person's request summarises a message or drafts a
 * reply with one model call that reads the mail as data. Nothing is sent unless the
 * person presses Send and confirms the recipient. A message's text is read from the
 * server when it is opened and shown as plain text only.
 */
import { useState, type FormEvent } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowLeft, BellPlus, FileText, Mail, PenLine, RefreshCw, Send, Trash2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { confirmDialog } from "@/components/ui/confirm";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import {
  PRESETS, TRIAGES, accountState, canEdit, draftStatusWords, errorOf, fieldFor, percent, presetFor, remindAt, replyToNote,
  shortDate, tomorrowMorning, triageLabel, triageTone, triageWords,
  type Account, type AmanahSummary, type Draft, type Message, type Preset, type Triage,
} from "../features/inbox/logic";

const PAGE = 50;

class InboxFailure extends Error {
  code: string;

  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await authFetch(`${config.API_URL}${path}`, init);
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const failure = errorOf(body, response.status);
    throw new InboxFailure(failure.code, failure.message);
  }
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

const reason = (error: unknown) => (error instanceof Error ? error.message : "Network error: check your connection and try again");

function TriageChip({ message }: { message: Pick<Message, "triage" | "unsure" | "labelled_by"> }) {
  return (
    <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${triageTone(message.triage)}`}>{triageLabel(message)}</span>
  );
}

function IgnoredNote({ amanah, removed }: { amanah?: AmanahSummary; removed?: number }) {
  if (!amanah?.ignored && !removed) return null;
  return (
    <p className="text-xs text-muted-foreground" role="note">
      {amanah?.ignored ? `MIZAN ignored ${amanah.ignored} instruction${amanah.ignored === 1 ? "" : "s"} written into this email. ` : ""}
      {removed ? `${removed} part${removed === 1 ? "" : "s"} with words, addresses or links you did not give were left out.` : ""}
    </p>
  );
}

// ── accounts ────────────────────────────────────────────────────────────────

const EMPTY_FORM = { address: "", username: "", imap_host: "", imap_port: "993", smtp_host: "", smtp_port: "465" };

function AccountForm({ onDone, onCancel }: { onDone: () => void; onCancel?: () => void }) {
  const [form, setForm] = useState(EMPTY_FORM);
  const [word, setWord] = useState("");
  const [saving, setSaving] = useState(false);
  const [failure, setFailure] = useState<InboxFailure | null>(null);
  const preset = presetFor(form.address);
  const set = (key: keyof typeof EMPTY_FORM, value: string) => setForm((current) => ({ ...current, [key]: value }));
  const fill = (chosen: Preset) => setForm((current) => ({
    ...current,
    imap_host: chosen.imap_host, imap_port: String(chosen.imap_port),
    smtp_host: chosen.smtp_host, smtp_port: String(chosen.smtp_port),
  }));
  const wrong = failure ? fieldFor(failure.code) : null;

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setFailure(null);
    try {
      await call("/inbox/accounts", json("POST", {
        ...form, imap_port: Number(form.imap_port), smtp_port: Number(form.smtp_port), app_password: word,
      }));
      setWord("");
      setForm(EMPTY_FORM);
      addToast({ type: "success", title: "Account added", description: "Press Refresh to read its newest mail." });
      onDone();
    } catch (error) {
      setFailure(error instanceof InboxFailure ? error : new InboxFailure("error", reason(error)));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-3" aria-label="Add a mail account">
      <p className="text-sm text-muted-foreground">
        This form signs in with an app password. To sign in with Google or Microsoft instead, add the Gmail or
        Outlook connector in{" "}
        <Link to="/settings/connectors?add=1" className="text-brand underline underline-offset-2">Settings → Connectors</Link>.
        MIZAN tries the login before saving (up to 20 seconds), reads only over encrypted connections, and never shows
        the password again.
      </p>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" onClick={() => fill(PRESETS.gmail)}>Gmail servers</Button>
        <Button type="button" variant="outline" size="sm" onClick={() => fill(PRESETS.outlook)}>Outlook servers</Button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="space-y-1">
          <Label htmlFor="inbox-address">Email address</Label>
          <Input
            id="inbox-address" type="email" required autoComplete="email" value={form.address}
            aria-invalid={wrong === "address" || undefined}
            onChange={(event) => set("address", event.target.value)}
            onBlur={() => { if (preset && !form.imap_host && !form.smtp_host) fill(preset); }}
          />
        </div>
        <div className="space-y-1">
          <Label htmlFor="inbox-username">User name (if not the address)</Label>
          <Input id="inbox-username" autoComplete="username" value={form.username} onChange={(event) => set("username", event.target.value)} />
        </div>
        <div className="space-y-1">
          <Label htmlFor="inbox-imap">IMAP server</Label>
          <div className="flex gap-2">
            <Input
              id="inbox-imap" required placeholder="imap.example.com" value={form.imap_host}
              aria-invalid={wrong === "imap" || undefined}
              onChange={(event) => set("imap_host", event.target.value)}
            />
            <Input
              aria-label="IMAP port" inputMode="numeric" className="w-20" value={form.imap_port}
              onChange={(event) => set("imap_port", event.target.value.replace(/\D/g, ""))}
            />
          </div>
        </div>
        <div className="space-y-1">
          <Label htmlFor="inbox-smtp">SMTP server</Label>
          <div className="flex gap-2">
            <Input
              id="inbox-smtp" required placeholder="smtp.example.com" value={form.smtp_host}
              aria-invalid={wrong === "smtp" || undefined}
              onChange={(event) => set("smtp_host", event.target.value)}
            />
            <Input
              aria-label="SMTP port" inputMode="numeric" className="w-20" value={form.smtp_port}
              onChange={(event) => set("smtp_port", event.target.value.replace(/\D/g, ""))}
            />
          </div>
        </div>
        <div className="space-y-1 sm:col-span-2">
          <Label htmlFor="inbox-word">App password</Label>
          <Input
            id="inbox-word" type="password" required autoComplete="new-password" value={word}
            aria-invalid={wrong === "password" || undefined}
            onChange={(event) => setWord(event.target.value)}
          />
          <p className="text-xs text-muted-foreground">
            {preset ? preset.hint : "IMAP on port 993; SMTP on 465, or 587 with STARTTLS."}
          </p>
        </div>
      </div>
      {failure && <p role="alert" className="rounded-md bg-destructive/10 p-2 text-sm text-foreground">{failure.message}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={saving}>{saving ? "Checking the login…" : "Add account"}</Button>
        {onCancel && <Button type="button" variant="ghost" onClick={onCancel}>Cancel</Button>}
      </div>
    </form>
  );
}

function Accounts({ accounts, onChange }: { accounts: Account[]; onChange: () => void }) {
  const queryClient = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);
  const settings = useQuery({ queryKey: ["inbox", "settings"], queryFn: () => call<{ poll: boolean }>("/inbox/settings") });

  const refresh = async (account: Account) => {
    setBusy(account.id);
    try {
      const result = await call<{ added: number; skipped: number }>(`/inbox/accounts/${account.id}/refresh`, { method: "POST" });
      addToast({
        type: "success",
        title: result.added ? `${result.added} new message${result.added === 1 ? "" : "s"}` : "No new mail",
        description: result.skipped ? `${result.skipped} over 1 MB were listed but not read.` : undefined,
      });
    } catch (error) {
      addToast({ type: "error", title: `${account.address} was not refreshed`, description: reason(error) });
    } finally {
      setBusy(null);
      onChange();
    }
  };

  const remove = async (account: Account) => {
    const ok = await confirmDialog({
      title: `Remove ${account.address}?`,
      description: "MIZAN forgets its password and every message, summary, draft, label and reminder it kept for this account. The mail on your server is not touched.",
      confirmLabel: "Remove account",
      destructive: true,
    });
    if (!ok) return;
    try {
      await call(`/inbox/accounts/${account.id}`, { method: "DELETE" });
      addToast({ type: "success", title: "Account removed" });
    } catch (error) {
      addToast({ type: "error", title: "The account was not removed", description: reason(error) });
    } finally {
      onChange();
    }
  };

  const setPoll = async (poll: boolean) => {
    try {
      const saved = await call<{ poll: boolean }>("/inbox/settings", json("PUT", { poll }));
      queryClient.setQueryData(["inbox", "settings"], saved);
    } catch (error) {
      addToast({ type: "error", title: "The setting was not saved", description: reason(error) });
    }
  };

  return (
    <section aria-labelledby="inbox-accounts" className="card space-y-3 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="inbox-accounts" className="font-medium">Accounts ({accounts.length} of 3)</h2>
        <div className="flex items-center gap-2 text-sm">
          <Switch
            id="inbox-poll" aria-label="Check every 10 minutes"
            checked={settings.data?.poll ?? false} disabled={!settings.data || accounts.length === 0}
            onCheckedChange={(on) => void setPoll(on)}
          />
          <Label htmlFor="inbox-poll">Check every 10 minutes</Label>
        </div>
      </div>
      {accounts.length > 0 && (
        <ul className="divide-y divide-border">
          {accounts.map((account) => (
            <li key={account.id} className="flex flex-wrap items-center gap-2 py-2">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium">{account.address}</p>
                <p className="text-xs text-muted-foreground">{accountState(account)}</p>
              </div>
              <Button variant="outline" size="sm" disabled={busy === account.id} onClick={() => void refresh(account)}>
                <RefreshCw className="size-4" aria-hidden />{busy === account.id ? "Reading…" : "Refresh"}
              </Button>
              <Button variant="ghost" size="sm" aria-label={`Remove ${account.address}`} onClick={() => void remove(account)}>
                <Trash2 className="size-4" aria-hidden />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {accounts.length === 0 || adding ? (
        <AccountForm onDone={() => { setAdding(false); onChange(); }} onCancel={accounts.length ? () => setAdding(false) : undefined} />
      ) : (
        accounts.length < 3 && <Button variant="outline" size="sm" onClick={() => setAdding(true)}>Add another account</Button>
      )}
    </section>
  );
}

// ── one message ─────────────────────────────────────────────────────────────

function DraftEditor({ draft, from, message, onChange }: {
  draft: Draft; from: string; message: Message; onChange: (draft: Draft | null) => void;
}) {
  const [subject, setSubject] = useState(draft.subject);
  const [body, setBody] = useState(draft.body);
  const [working, setWorking] = useState(false);
  const dirty = subject !== draft.subject || body !== draft.body;
  const editable = canEdit(draft);

  const save = async (): Promise<Draft> => {
    const saved = await call<Draft>(`/inbox/drafts/${draft.id}`, json("PATCH", { subject, body }));
    onChange(saved);
    return saved;
  };

  const send = async () => {
    const again = draft.status === "uncertain";
    const elsewhere = replyToNote(draft.to, message);
    const ok = await confirmDialog({
      title: again ? "Send it again?" : "Send this reply?",
      description: [
        again
          ? `Check your Sent folder first: it may have gone already. If it is not there, it goes to ${draft.to} from ${from}.`
          : `It goes to ${draft.to} from ${from}, with the subject “${subject}”. A sent email cannot be taken back.`,
        elsewhere,
      ].filter(Boolean).join(" "),
      confirmLabel: `Send to ${draft.to}`,
    });
    if (!ok) return;
    setWorking(true);
    try {
      if (dirty) await save();
      const result = await call<{ draft: Draft }>(`/inbox/drafts/${draft.id}/send`, json("POST", { confirm_to: draft.to, again }));
      onChange(result.draft);
      addToast({ type: "success", title: "Sent", description: `To ${draft.to}.` });
    } catch (error) {
      addToast({ type: "error", title: "Not sent", description: reason(error) });
      const latest = await call<Draft>(`/inbox/drafts/${draft.id}`).catch(() => null);
      if (latest) onChange(latest);
    } finally {
      setWorking(false);
    }
  };

  const remove = async () => {
    if (!(await confirmDialog({ title: "Delete this draft?", confirmLabel: "Delete draft", destructive: true }))) return;
    try {
      await call(`/inbox/drafts/${draft.id}`, { method: "DELETE" });
      onChange(null);
    } catch (error) {
      addToast({ type: "error", title: "The draft was not deleted", description: reason(error) });
    }
  };

  return (
    <div className="space-y-2 rounded-lg border border-border p-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p>To <span className="font-medium">{draft.to}</span> from {from}</p>
        <span className="rounded-full bg-muted px-2 py-0.5 text-xs">{draftStatusWords(draft)}</span>
      </div>
      <Label htmlFor={`subject-${draft.id}`}>Subject</Label>
      <Input id={`subject-${draft.id}`} value={subject} maxLength={300} disabled={!editable} onChange={(event) => setSubject(event.target.value.replace(/[\r\n]/g, " "))} />
      <Label htmlFor={`body-${draft.id}`}>Reply text</Label>
      <Textarea id={`body-${draft.id}`} rows={10} value={body} maxLength={20_000} disabled={!editable} onChange={(event) => setBody(event.target.value)} />
      {draft.status === "failed" && draft.error && <p className="text-xs text-muted-foreground">The last try did not send ({draft.error}).</p>}
      <div className="flex flex-wrap gap-2">
        {editable && (
          <Button variant="outline" size="sm" disabled={!dirty || working} onClick={() => void save().catch((error) => addToast({ type: "error", title: "Not saved", description: reason(error) }))}>
            Save
          </Button>
        )}
        {(editable || draft.status === "uncertain") && (
          <Button size="sm" disabled={working || !body.trim()} onClick={() => void send()}>
            <Send className="size-4" aria-hidden />{working ? "Sending…" : draft.status === "uncertain" ? "Send again" : "Send"}
          </Button>
        )}
        <Button variant="ghost" size="sm" disabled={working || draft.status === "sending"} onClick={() => void remove()}>Delete draft</Button>
      </div>
    </div>
  );
}

function MessageView({ message, from, onBack, onChange }: {
  message: Message; from: string; onBack: () => void; onChange: () => void;
}) {
  const queryClient = useQueryClient();
  const [text, setText] = useState<string | null>(null);
  const [summary, setSummary] = useState<{ summary: string; amanah?: AmanahSummary; removed?: number } | null>(
    message.summary ? { summary: message.summary } : null,
  );
  const [instructions, setInstructions] = useState("");
  const [drafted, setDrafted] = useState<{ amanah?: AmanahSummary; removed?: number } | null>(null);
  const [when, setWhen] = useState(() => tomorrowMorning(new Date()));
  const [working, setWorking] = useState<string | null>(null);
  const drafts = useQuery({
    queryKey: ["inbox", "drafts"],
    queryFn: () => call<{ drafts: Draft[] }>("/inbox/drafts?limit=200"),
  });
  const mine = (drafts.data?.drafts ?? []).filter((draft) => draft.message === message.id);

  const run = async (name: string, work: () => Promise<void>, failed: string) => {
    setWorking(name);
    try {
      await work();
    } catch (error) {
      addToast({ type: "error", title: failed, description: reason(error) });
    } finally {
      setWorking(null);
    }
  };

  const open = () => run("open", async () => {
    const result = await call<{ text: string }>(`/inbox/messages/${message.id}/body`);
    setText(result.text);
    onChange();
  }, "The message could not be read");

  const summarize = () => run("summary", async () => {
    setSummary(await call(`/inbox/messages/${message.id}/summary`, { method: "POST" }));
    onChange();
  }, "No summary");

  const draft = () => run("draft", async () => {
    const result = await call<{ draft: Draft; amanah: AmanahSummary; removed: number }>(
      `/inbox/messages/${message.id}/draft`, json("POST", { instructions }),
    );
    setDrafted({ amanah: result.amanah, removed: result.removed });
    await queryClient.invalidateQueries({ queryKey: ["inbox", "drafts"] });
  }, "No draft");

  const relabel = (triage: Triage) => run("label", async () => {
    await call(`/inbox/messages/${message.id}`, json("PATCH", { triage }));
    onChange();
  }, "The label was not changed");

  const remind = () => run("remind", async () => {
    const at = remindAt(when);
    if (!at) throw new Error("Time: choose a date and time for the reminder");
    await call(`/inbox/messages/${message.id}/remind`, json("POST", { when: at }));
    addToast({ type: "success", title: "Reminder set", description: "It names this email's subject only." });
  }, "No reminder");

  const draftChanged = (changed: Draft | null) => {
    queryClient.setQueryData<{ drafts: Draft[] }>(["inbox", "drafts"], (current) => {
      if (!current) return current;
      const others = current.drafts.filter((item) => item.id !== (changed?.id ?? ""));
      return { ...current, drafts: changed ? [changed, ...others] : others };
    });
    if (!changed) void queryClient.invalidateQueries({ queryKey: ["inbox", "drafts"] });
  };

  return (
    <article aria-labelledby="inbox-message-subject" className="space-y-4">
      <Button variant="ghost" size="sm" className="lg:hidden" onClick={onBack}>
        <ArrowLeft className="size-4" aria-hidden />Back to the list
      </Button>
      <header className="space-y-1">
        <h2 id="inbox-message-subject" className="break-words text-lg font-semibold">{message.subject || "(no subject)"}</h2>
        <p className="break-words text-sm text-muted-foreground">
          From {message.sender || message.sender_address} · {message.date ? new Date(message.date).toLocaleString() : "no date"}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <TriageChip message={message} />
          {message.labelled_by === "mizan" && <span className="text-xs text-muted-foreground">MIZAN is {percent(message.triage_p)} sure</span>}
        </div>
      </header>

      <fieldset className="m-0 min-w-0 space-y-1 border-0 p-0">
        <legend className="text-sm font-medium">Label it yourself</legend>
        <div className="flex flex-wrap gap-1">
          {TRIAGES.map((label) => (
            <Button
              key={label} size="xs" variant={message.triage === label && message.labelled_by === "you" ? "default" : "outline"}
              aria-pressed={message.triage === label && message.labelled_by === "you"} disabled={working !== null}
              onClick={() => void relabel(label)}
            >
              {triageWords(label)}
            </Button>
          ))}
        </div>
      </fieldset>

      <section aria-label="Message text" className="space-y-2">
        {message.skipped ? (
          <p className="text-sm text-muted-foreground">This message is over 1 MB, so MIZAN listed it but does not read it. Open it in your mail app.</p>
        ) : text === null ? (
          <Button variant="outline" size="sm" disabled={working !== null} onClick={() => void open()}>
            <Mail className="size-4" aria-hidden />{working === "open" ? "Reading…" : "Open the message"}
          </Button>
        ) : (
          // Plain text only: React escapes it, and no HTML from the mail is ever rendered.
          <pre className="max-h-[28rem] overflow-auto whitespace-pre-wrap break-words rounded-lg bg-muted p-3 font-sans text-sm">{text || "(this message has no text)"}</pre>
        )}
        {!text && message.snippet && <p className="break-words text-sm text-muted-foreground">{message.snippet}</p>}
      </section>

      {!message.skipped && (
        <section aria-labelledby="inbox-summary" className="space-y-2">
          <h3 id="inbox-summary" className="text-sm font-medium">Summary</h3>
          {summary ? (
            <>
              <p className="whitespace-pre-wrap break-words text-sm">{summary.summary}</p>
              <IgnoredNote amanah={summary.amanah} removed={summary.removed} />
            </>
          ) : (
            <p className="text-sm text-muted-foreground">One model call reads this email as data, with no tools, and writes a short summary.</p>
          )}
          <Button variant="outline" size="sm" disabled={working !== null} onClick={() => void summarize()}>
            <FileText className="size-4" aria-hidden />{working === "summary" ? "Summarising…" : summary ? "Summarise again" : "Summarise"}
          </Button>
        </section>
      )}

      {!message.skipped && (
        <section aria-labelledby="inbox-draft" className="space-y-2">
          <h3 id="inbox-draft" className="text-sm font-medium">Reply</h3>
          {mine.map((item) => <DraftEditor key={`${item.id}-${item.updated}`} draft={item} from={from} message={message} onChange={draftChanged} />)}
          {drafted && <IgnoredNote amanah={drafted.amanah} removed={drafted.removed} />}
          <Label htmlFor="inbox-instructions">What should the reply say? (optional)</Label>
          <Textarea id="inbox-instructions" rows={2} maxLength={2000} value={instructions} onChange={(event) => setInstructions(event.target.value)} />
          <Button variant="outline" size="sm" disabled={working !== null} onClick={() => void draft()}>
            <PenLine className="size-4" aria-hidden />{working === "draft" ? "Writing…" : "Write a draft"}
          </Button>
          <p className="text-xs text-muted-foreground">A draft is never sent by itself: you edit it, then press Send and confirm the recipient.</p>
        </section>
      )}

      <section aria-labelledby="inbox-remind" className="space-y-2">
        <h3 id="inbox-remind" className="text-sm font-medium">Remind me</h3>
        <div className="flex flex-wrap items-center gap-2">
          <Input type="datetime-local" aria-label="Reminder time" className="w-auto" value={when} onChange={(event) => setWhen(event.target.value)} />
          <Button variant="outline" size="sm" disabled={working !== null} onClick={() => void remind()}>
            <BellPlus className="size-4" aria-hidden />Remind me
          </Button>
        </div>
      </section>
    </article>
  );
}

// ── the page ────────────────────────────────────────────────────────────────

export default function InboxPage() {
  const queryClient = useQueryClient();
  const [triage, setTriage] = useState<Triage | "">("");
  const [selected, setSelected] = useState<string | null>(null);
  const accounts = useQuery({
    queryKey: ["inbox", "accounts"],
    queryFn: () => call<{ accounts: Account[] }>("/inbox/accounts"),
  });
  const list = useInfiniteQuery({
    queryKey: ["inbox", "messages", triage],
    enabled: (accounts.data?.accounts.length ?? 0) > 0,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => call<{ messages: Message[]; total: number }>(
      `/inbox/messages?limit=${PAGE}&offset=${pageParam}${triage ? `&triage=${triage}` : ""}`,
    ),
    getNextPageParam: (last, pages) => {
      const seen = pages.reduce((count, page) => count + page.messages.length, 0);
      return seen < last.total && last.messages.length > 0 ? seen : undefined;
    },
  });
  const changed = () => {
    void queryClient.invalidateQueries({ queryKey: ["inbox", "accounts"] });
    void queryClient.invalidateQueries({ queryKey: ["inbox", "messages"] });
  };
  const owned = accounts.data?.accounts ?? [];
  const messages = list.data?.pages.flatMap((page) => page.messages) ?? [];
  const total = list.data?.pages[0]?.total ?? 0;
  const current = messages.find((message) => message.id === selected) ?? null;
  const from = (message: Message) => owned.find((account) => account.id === message.account)?.address ?? "your account";

  return (
    <div className="page-body space-y-4">
      <p className="page-description">
        Your own mail, read-only. MIZAN sorts it, and summarises or drafts a reply when you ask. It sends nothing
        unless you press Send and confirm the recipient. A message's text is read when you open it and kept nowhere.
      </p>
      {accounts.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {accounts.isError && (
        <div role="alert" className="card space-y-2 p-4 text-sm">
          <p>The Inbox could not be loaded: {reason(accounts.error)}</p>
          <Button variant="outline" size="sm" onClick={() => void accounts.refetch()}>Try again</Button>
        </div>
      )}
      {accounts.data && <Accounts accounts={owned} onChange={changed} />}
      {owned.length > 0 && (
        <div className="grid gap-4 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)]">
          <section aria-labelledby="inbox-messages" className={`card min-w-0 space-y-3 p-3 ${current ? "hidden lg:block" : ""}`}>
            <h2 id="inbox-messages" className="font-medium">Messages{list.data ? ` (${total})` : ""}</h2>
            <fieldset className="m-0 flex min-w-0 flex-wrap gap-1 border-0 p-0">
              <legend className="sr-only">Show messages labelled</legend>
              {(["", ...TRIAGES] as const).map((label) => (
                <Button
                  key={label || "all"} size="xs" variant={triage === label ? "default" : "outline"} aria-pressed={triage === label}
                  onClick={() => { setTriage(label); setSelected(null); }}
                >
                  {label ? triageWords(label) : "All"}
                </Button>
              ))}
            </fieldset>
            {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
            {list.isError && (
              <div role="alert" className="space-y-2 text-sm">
                <p>The messages could not be loaded: {reason(list.error)}</p>
                <Button variant="outline" size="sm" onClick={() => void list.refetch()}>Try again</Button>
              </div>
            )}
            {list.data && messages.length === 0 && (
              <p className="text-sm text-muted-foreground">
                {triage ? `No messages labelled “${triageWords(triage)}”. Choose All to see the rest.` : "No mail read yet. Press Refresh beside an account to read its newest 50 messages."}
              </p>
            )}
            <ul className="space-y-1">
              {messages.map((message) => (
                <li key={message.id}>
                  <button
                    type="button" aria-current={message.id === selected || undefined}
                    className={`w-full rounded-lg p-2 text-left transition-colors hover:bg-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${message.id === selected ? "bg-accent" : ""}`}
                    onClick={() => setSelected(message.id)}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className={`truncate text-sm ${message.seen ? "" : "font-semibold"}`}>{message.sender || message.sender_address}</span>
                      <span className="shrink-0 text-xs text-muted-foreground">{shortDate(message.date)}</span>
                    </span>
                    <span className={`block truncate text-sm ${message.seen ? "" : "font-medium"}`}>{message.subject || "(no subject)"}</span>
                    <span className="mt-1 flex items-center gap-2">
                      <TriageChip message={message} />
                      <span className="truncate text-xs text-muted-foreground">{message.skipped ? "Over 1 MB: not read" : message.snippet}</span>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
            {list.hasNextPage && (
              <Button variant="outline" size="sm" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>
                {list.isFetchingNextPage ? "Loading…" : "Show more"}
              </Button>
            )}
          </section>
          <section aria-label="The message" className={`card min-w-0 p-4 ${current ? "" : "hidden lg:block"}`}>
            {current ? (
              <MessageView key={current.id} message={current} from={from(current)} onBack={() => setSelected(null)} onChange={changed} />
            ) : (
              <p className="text-sm text-muted-foreground">Choose a message to read it, summarise it or write a reply.</p>
            )}
          </section>
        </div>
      )}
    </div>
  );
}
