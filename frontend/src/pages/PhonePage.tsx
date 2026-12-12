/**
 * Settings → Phone (docs/phone.md): the name a person's texts and calls carry, their
 * own phone linked by a texted 6-digit code, the contacts they may name in a chat,
 * and every text and call MIZAN made for them with its cost. Texts and calls are
 * started from a chat and always asked first; nothing here sends a text to anyone
 * but the person's own phone.
 */
import { useState, type FormEvent } from "react";
import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { confirmDialog } from "@/components/ui/confirm";
import { PageHeader } from "../app/PageHeader";
import { addToast } from "../components/Toast";
import { config } from "../config";
import { authFetch } from "../utils/authFetch";
import {
  callCost, codeReady, digits, duration, errorOf, heard, linkStep, money, priceLine, readiness, statusTone,
  statusWords, textKind, usageLine, when, type Call, type Contact, type Page, type PhoneStatus, type SentText,
} from "../features/phone/logic";

const PAGE = 20;

class PhoneFailure extends Error {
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
    throw new PhoneFailure(failure.code, failure.message);
  }
  return body as T;
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

const reason = (error: unknown) => (error instanceof Error ? error.message : "Network error: check your connection and try again");

function Status({ status }: { status: string }) {
  return <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${statusTone(status)}`}>{statusWords(status)}</span>;
}

function Failure({ error }: { error: string | null }) {
  if (!error) return null;
  return <p role="alert" className="rounded-md bg-destructive/10 p-2 text-sm text-foreground">{error}</p>;
}

// ── the name texts and calls carry ──────────────────────────────────────────

function NameForm({ status, onDone }: { status: PhoneStatus; onDone: () => void }) {
  const [name, setName] = useState(status.name || status.name_suggested);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const shown = name.trim() || "your name";

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      await call("/phone", json("PATCH", { name: name.trim() }));
      addToast({ type: "success", title: "Name saved" });
      onDone();
    } catch (failure) {
      setError(reason(failure));
    } finally {
      setSaving(false);
    }
  };

  return (
    <section aria-labelledby="phone-name" className="card space-y-3 p-4">
      <h3 id="phone-name" className="font-medium">Your name</h3>
      <p className="text-sm text-muted-foreground">
        Every text ends “- {shown}, sent with MIZAN. Reply STOP to opt out.” and every call says it is for {shown}.
        {!status.name && " Texts and calls wait until you save it."}
      </p>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-2">
        <div className="min-w-0 flex-1 space-y-1">
          <Label htmlFor="phone-name-input">Name on your texts and calls</Label>
          <Input
            id="phone-name-input" required maxLength={60} autoComplete="name" value={name}
            onChange={(event) => setName(event.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" disabled={saving || !name.trim()}>{saving ? "Saving…" : "Save name"}</Button>
      </form>
      <Failure error={error} />
    </section>
  );
}

// ── your own phone, linked by a texted code ─────────────────────────────────

function LinkSection({ status, onDone }: { status: PhoneStatus; onDone: () => void }) {
  const [number, setNumber] = useState("");
  const [code, setCode] = useState("");
  const [sentTo, setSentTo] = useState<string | null>(null);
  const [another, setAnother] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const step = another && !status.linked ? "number" : linkStep(status, sentTo !== null);

  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (failure) {
      setError(reason(failure));
    } finally {
      setBusy(false);
    }
  };

  const sendCode = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      const sent = await call<{ to: string }>("/phone/link", json("POST", { number: number.trim() }));
      setSentTo(sent.to);
      setAnother(false);
      setCode("");
      onDone();
    });
  };

  const confirm = (event: FormEvent) => {
    event.preventDefault();
    void run(async () => {
      await call("/phone/link/confirm", json("POST", { code }));
      setSentTo(null);
      setCode("");
      addToast({ type: "success", title: "Phone linked", description: "Text MIZAN's number from it and MIZAN answers by text." });
      onDone();
    });
  };

  const unlink = async () => {
    const ok = await confirmDialog({
      title: `Unlink ${status.linked?.display ?? "your phone"}?`,
      description: "Texts from it are no longer read as yours, and MIZAN no longer answers it. Your sent texts and calls stay listed below.",
      confirmLabel: "Unlink phone",
      destructive: true,
    });
    if (!ok) return;
    void run(async () => {
      await call("/phone/link", { method: "DELETE" });
      addToast({ type: "success", title: "Phone unlinked" });
      onDone();
    });
  };

  return (
    <section aria-labelledby="phone-link" className="card space-y-3 p-4">
      <h3 id="phone-link" className="font-medium">Your phone</h3>
      {step === "linked" && status.linked && (
        <>
          <p className="text-sm">
            Linked: <span className="font-medium">{status.linked.display}</span>
            <span className="text-muted-foreground"> since {when(status.linked.linked)}</span>
          </p>
          <p className="text-sm text-muted-foreground">
            Text {status.number_display || "MIZAN's number"} from this phone and MIZAN answers by text. A text is read as
            your words only: it never starts a text, a call or any other action by itself.
          </p>
          <Button variant="destructive" size="sm" disabled={busy} onClick={() => void unlink()}>Unlink phone</Button>
        </>
      )}
      {step === "number" && (
        <form onSubmit={sendCode} className="space-y-2" aria-label="Link your phone">
          <p className="text-sm text-muted-foreground">
            MIZAN texts your phone a 6-digit code{status.texts ? ` (one text, ${money(status.sms_usd)})` : ""}. Once
            linked, you can text MIZAN from it.
          </p>
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-0 flex-1 space-y-1">
              <Label htmlFor="phone-number">Your phone number</Label>
              <Input
                id="phone-number" type="tel" inputMode="tel" autoComplete="tel" required maxLength={40}
                placeholder="+44 7700 900123" value={number} onChange={(event) => setNumber(event.target.value)}
              />
            </div>
            <Button type="submit" disabled={busy || !status.texts || number.trim().length < 3}>
              {busy ? "Sending…" : "Text me a code"}
            </Button>
          </div>
          <p className="text-xs text-muted-foreground">Write it with + and your country code.</p>
        </form>
      )}
      {step === "code" && (
        <form onSubmit={confirm} className="space-y-2" aria-label="Enter the code">
          <p className="text-sm text-muted-foreground">
            A code was texted{sentTo ? ` to ${sentTo}` : " to your phone"}. It works for 10 minutes; five wrong tries end it.
          </p>
          <div className="flex flex-wrap items-end gap-2">
            <div className="space-y-1">
              <Label htmlFor="phone-code">6-digit code</Label>
              <Input
                id="phone-code" inputMode="numeric" autoComplete="one-time-code" required className="w-32 tracking-widest"
                value={code} onChange={(event) => setCode(digits(event.target.value))}
              />
            </div>
            <Button type="submit" disabled={busy || !codeReady(code)}>{busy ? "Checking…" : "Link this phone"}</Button>
            <Button
              type="button" variant="ghost" disabled={busy}
              onClick={() => { setAnother(true); setSentTo(null); setCode(""); setError(null); }}
            >
              Use another number
            </Button>
          </div>
        </form>
      )}
      <Failure error={error} />
    </section>
  );
}

// ── contacts a person may name in a chat ────────────────────────────────────

function Contacts() {
  const queryClient = useQueryClient();
  const [name, setName] = useState("");
  const [number, setNumber] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const list = useInfiniteQuery({
    queryKey: ["phone", "contacts"],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => call<Page<Contact>>(`/phone/contacts?limit=${PAGE}&offset=${pageParam}`),
    getNextPageParam: (last) => (last.offset + last.items.length < last.total && last.items.length > 0 ? last.offset + last.items.length : undefined),
  });
  const contacts = list.data?.pages.flatMap((page) => page.items) ?? [];
  const changed = () => void queryClient.invalidateQueries({ queryKey: ["phone", "contacts"] });

  const add = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await call("/phone/contacts", json("POST", { name: name.trim(), number: number.trim() }));
      setName("");
      setNumber("");
      changed();
    } catch (failure) {
      setError(reason(failure));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (contact: Contact) => {
    try {
      await call(`/phone/contacts/${encodeURIComponent(contact.id)}`, { method: "DELETE" });
      addToast({ type: "success", title: `${contact.name} removed` });
    } catch (failure) {
      addToast({ type: "error", title: `${contact.name} was not removed`, description: reason(failure) });
    } finally {
      changed();
    }
  };

  return (
    <section aria-labelledby="phone-contacts" className="card space-y-3 p-4">
      <h3 id="phone-contacts" className="font-medium">Contacts{list.data ? ` (${list.data.pages[0]?.total ?? 0})` : ""}</h3>
      <p className="text-sm text-muted-foreground">
        Names you may say in a chat (“text Mum I am on my way”). MIZAN texts or calls only a number you typed here or
        in the chat, never one it read on a page, an email or a file.
      </p>
      {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {list.isError && (
        <div role="alert" className="space-y-2 text-sm">
          <p>Your contacts could not be loaded: {reason(list.error)}</p>
          <Button variant="outline" size="sm" onClick={() => void list.refetch()}>Try again</Button>
        </div>
      )}
      {list.data && contacts.length === 0 && <p className="text-sm text-muted-foreground">No contacts yet. Add one below.</p>}
      {contacts.length > 0 && (
        <ul className="divide-y rounded-lg border">
          {contacts.map((contact) => (
            <li key={contact.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-sm">
              <span className="min-w-0">
                <span className="font-medium">{contact.name}</span>
                <span className="ml-2 text-muted-foreground">{contact.display}</span>
              </span>
              <Button size="sm" variant="ghost" aria-label={`Remove ${contact.name}`} onClick={() => void remove(contact)}>Remove</Button>
            </li>
          ))}
        </ul>
      )}
      {list.hasNextPage && (
        <Button variant="outline" size="sm" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show more</Button>
      )}
      <form onSubmit={add} className="grid items-end gap-2 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_auto]" aria-label="Add a contact">
        <div className="min-w-0 space-y-1">
          <Label htmlFor="contact-name">Contact name</Label>
          <Input id="contact-name" required maxLength={60} value={name} onChange={(event) => setName(event.target.value)} />
        </div>
        <div className="min-w-0 space-y-1">
          <Label htmlFor="contact-number">Their number</Label>
          <Input
            id="contact-number" type="tel" inputMode="tel" required maxLength={40} placeholder="+44 7700 900456"
            value={number} onChange={(event) => setNumber(event.target.value)}
          />
        </div>
        <Button type="submit" variant="outline" disabled={busy || !name.trim() || number.trim().length < 3}>
          {busy ? "Adding…" : "Add contact"}
        </Button>
      </form>
      <Failure error={error} />
    </section>
  );
}

// ── what MIZAN sent and placed, with what it cost ───────────────────────────

function useHistory<T>(kind: "texts" | "calls") {
  return useInfiniteQuery({
    queryKey: ["phone", kind],
    initialPageParam: 0,
    queryFn: ({ pageParam }) => call<Page<T>>(`/phone/${kind}?limit=${PAGE}&offset=${pageParam}`),
    getNextPageParam: (last) => (last.offset + last.items.length < last.total && last.items.length > 0 ? last.offset + last.items.length : undefined),
  });
}

function Texts() {
  const list = useHistory<SentText>("texts");
  const texts = list.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <section aria-labelledby="phone-texts" className="card space-y-3 p-4">
      <h3 id="phone-texts" className="font-medium">Texts{list.data ? ` (${list.data.pages[0]?.total ?? 0})` : ""}</h3>
      {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {list.isError && (
        <div role="alert" className="space-y-2 text-sm">
          <p>Your texts could not be loaded: {reason(list.error)}</p>
          <Button variant="outline" size="sm" onClick={() => void list.refetch()}>Try again</Button>
        </div>
      )}
      {list.data && texts.length === 0 && (
        <p className="text-sm text-muted-foreground">No texts yet. Ask in a chat, for example “text Mum I am on my way”; MIZAN asks you first.</p>
      )}
      <ul className="space-y-2">
        {texts.map((text) => (
          <li key={text.id} className="space-y-1 rounded-lg border p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{textKind(text.kind)}</span>
              <span className="text-muted-foreground">
                {text.kind === "reply" ? "to your phone" : `to ${text.name ? `${text.name} · ` : ""}${text.display}`}
              </span>
              <Status status={text.status} />
              <span className="ml-auto text-muted-foreground">{money(text.cost_usd)}</span>
            </div>
            {text.body
              ? <p className="whitespace-pre-wrap break-words">{text.body}</p>
              : <p className="text-muted-foreground">The code itself is not kept.</p>}
            <p className="text-xs text-muted-foreground">
              {when(text.created)} · {text.segments} {text.segments === 1 ? "part" : "parts"}
            </p>
          </li>
        ))}
      </ul>
      {list.hasNextPage && (
        <Button variant="outline" size="sm" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show more</Button>
      )}
    </section>
  );
}

function CallDetail({ id }: { id: string }) {
  const detail = useQuery({ queryKey: ["phone", "call", id], queryFn: () => call<Call>(`/phone/calls/${encodeURIComponent(id)}`) });
  if (detail.isLoading) return <p className="text-sm text-muted-foreground">Loading…</p>;
  if (detail.isError) {
    return (
      <div role="alert" className="space-y-2 text-sm">
        <p>This call could not be loaded: {reason(detail.error)}</p>
        <Button variant="outline" size="sm" onClick={() => void detail.refetch()}>Try again</Button>
      </div>
    );
  }
  const found = detail.data;
  if (!found) return null;
  const answers = found.answers ?? [];
  return (
    <div className="space-y-2 border-t pt-2 text-sm">
      <p><span className="text-muted-foreground">MIZAN said: </span>{found.script}</p>
      {found.questions.length === 0 && <p className="text-muted-foreground">It asked nothing.</p>}
      {found.questions.length > 0 && (
        <ol className="list-decimal space-y-1 pl-5">
          {found.questions.map((question, step) => {
            const answer = answers.find((item) => item.step === step);
            return (
              <li key={step}>
                <p>{question}</p>
                {answer
                  ? <p className="text-muted-foreground">“{answer.answer || "(nothing was heard)"}”{heard(answer.confidence) ? `, ${heard(answer.confidence)}` : ""}</p>
                  : <p className="text-muted-foreground">No answer.</p>}
              </li>
            );
          })}
        </ol>
      )}
      <p className="text-xs text-muted-foreground">Spoken answers are written down by Twilio's speech recognition and may be wrong. The call was not recorded.</p>
    </div>
  );
}

function Calls() {
  const list = useHistory<Call>("calls");
  const [open, setOpen] = useState<string | null>(null);
  const calls = list.data?.pages.flatMap((page) => page.items) ?? [];
  return (
    <section aria-labelledby="phone-calls" className="card space-y-3 p-4">
      <h3 id="phone-calls" className="font-medium">Calls{list.data ? ` (${list.data.pages[0]?.total ?? 0})` : ""}</h3>
      {list.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
      {list.isError && (
        <div role="alert" className="space-y-2 text-sm">
          <p>Your calls could not be loaded: {reason(list.error)}</p>
          <Button variant="outline" size="sm" onClick={() => void list.refetch()}>Try again</Button>
        </div>
      )}
      {list.data && calls.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No calls yet. Ask in a chat, for example “call the clinic and ask if they are open Saturday”; MIZAN shows you
          every word first, and the call opens by saying it is an AI.
        </p>
      )}
      <ul className="space-y-2">
        {calls.map((item) => (
          <li key={item.id} className="space-y-2 rounded-lg border p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">Call to {item.name ? `${item.name} · ` : ""}{item.display}</span>
              <Status status={item.status} />
              <span className="ml-auto text-muted-foreground">{callCost(item)}</span>
            </div>
            <p className="text-xs text-muted-foreground">
              {when(item.created)}{item.duration_s ? ` · ${duration(item.duration_s)}` : ""}
            </p>
            <Button
              size="sm" variant="ghost" aria-expanded={open === item.id}
              onClick={() => setOpen(open === item.id ? null : item.id)}
            >
              {open === item.id ? "Hide what was said" : "Show what was said"}
            </Button>
            {open === item.id && <CallDetail id={item.id} />}
          </li>
        ))}
      </ul>
      {list.hasNextPage && (
        <Button variant="outline" size="sm" disabled={list.isFetchingNextPage} onClick={() => void list.fetchNextPage()}>Show more</Button>
      )}
    </section>
  );
}

export default function PhonePage() {
  const queryClient = useQueryClient();
  const status = useQuery({ queryKey: ["phone", "status"], queryFn: () => call<PhoneStatus>("/phone") });
  const changed = () => void queryClient.invalidateQueries({ queryKey: ["phone"] });
  const missing = status.data ? readiness(status.data) : null;

  return (
    <div className="page-wrapper">
      <PageHeader sub title="Phone" description="Texts and calls MIZAN makes for you through Twilio — part of Bab (باب)." />
      <div className="page-body mx-auto w-full max-w-3xl space-y-4">
        {status.isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {status.isError && (
          <div role="alert" className="card space-y-2 p-4 text-sm">
            <p>Phone settings could not be loaded: {reason(status.error)}</p>
            <Button variant="outline" size="sm" onClick={() => void status.refetch()}>Try again</Button>
          </div>
        )}
        {status.data && (
          <>
            {missing && <p role="note" className="card p-4 text-sm">{missing}</p>}
            <p className="text-sm text-muted-foreground">
              MIZAN texts or calls someone only when you ask in a chat, and asks you first every time, showing the number,
              every word and the cost. Calls run from 08:00 to 21:00 where the phone is, never to emergency or premium-rate
              numbers. {priceLine(status.data)} {usageLine(status.data)}
            </p>
            <NameForm key={status.data.name} status={status.data} onDone={changed} />
            <LinkSection status={status.data} onDone={changed} />
            <Contacts />
            <Texts />
            <Calls />
          </>
        )}
      </div>
    </div>
  );
}
