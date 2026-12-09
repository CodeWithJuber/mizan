/**
 * /help: what MIZAN can do, in plain words. Four kinds of work, each with an
 * example that a button puts into a new chat's message box (nothing is sent
 * until the person sends it), and what MIZAN checks, each with its own name.
 */
import { Link, useNavigate } from "react-router-dom";
import { Bot, Code2, Hourglass, Timer } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Button } from "@/components/ui/button";
import { PageHeader } from "../app/PageHeader";
import { useChatActions } from "../features/chat/ChatProvider";

interface Kind {
  icon: LucideIcon;
  title: string;
  what: string;
  prompt: string;
}

export const KINDS: Kind[] = [
  {
    icon: Hourglass,
    title: "A long task with a result",
    what:
      "Research, compare and write it up. The work goes on if you close the tab, and your device can tell you when the answer is ready.",
    prompt:
      "Compare three ways to send money from the UK to Pakistan this month: their fees, how long each takes, and the source for each figure. End with a short table.",
  },
  {
    icon: Code2,
    title: "Coding on a project",
    what:
      "MIZAN writes and runs code in a project of yours, shows a preview, and asks before it changes files. Your projects are under Code.",
    prompt: "Make a small web page that turns a Gregorian date into its Hijri date, and show me a preview.",
  },
  {
    icon: Bot,
    title: "An agent you build",
    what:
      "An agent of your own with its instructions, tools and the moments it stops to ask you. You can keep it to yourself, change it or delete it under Agents.",
    prompt:
      "Help me make an agent that drafts short, polite replies to customer emails and asks me before it sends anything.",
  },
  {
    icon: Timer,
    title: "An agent that works alone",
    what:
      "A watcher runs a task for you every day, around a prayer or when a page changes, and posts what it found. Anything it wants to change waits for you.",
    prompt: "Every morning at 7, find three news stories about solar energy and send me their headlines with links.",
  },
];

/** What MIZAN checks, in plain words, with the name the code and docs use. */
const CHECKS: { name: string; what: string; where?: { to: string; label: string } }[] = [
  {
    name: "Ahl al-Dhikr",
    what:
      "When you ask about the world, each claim in the model's answer is looked up in Wikipedia or on the web, and the answer shows which ones a source supports or contradicts.",
  },
  {
    name: "Sidq",
    what:
      "Quran and hadith text is quoted from the source, never from the model's memory. A changed quote is replaced by the real text, and wrong sums are corrected.",
  },
  {
    name: "Sakk",
    what: "Every action MIZAN takes or holds for you gets a signed receipt that you can check later.",
    where: { to: "/settings/receipts", label: "Your receipts" },
  },
  {
    name: "Mahw",
    what:
      "Deleting a chat erases it everywhere MIZAN kept something from it, and you get a record of what was removed.",
    where: { to: "/library/memory", label: "What MIZAN keeps" },
  },
  {
    name: "Muraqabah",
    what: "Notices from your watchers are held during salah: from 5 minutes before each adhan until 20 minutes after it.",
    where: { to: "/automations/watchers", label: "Your watchers" },
  },
];

export default function HelpPage() {
  const { setInput } = useChatActions();
  const navigate = useNavigate();
  const start = (prompt: string) => {
    setInput(prompt);
    navigate("/chat");
  };
  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <PageHeader
        title="What MIZAN can do"
        description="Four kinds of work, and what MIZAN checks while it does them."
      />
      <div className="page-body mx-auto w-full max-w-4xl">
        <section aria-labelledby="kinds-title" className="space-y-3">
          <h2 id="kinds-title" className="text-base font-semibold">Kinds of work</h2>
          <p className="text-sm text-muted-foreground">
            Each button puts its example into a new chat. Change the words if you like, then send it.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            {KINDS.map(({ icon: Icon, title, what, prompt }) => (
              <article key={title} className="flex flex-col gap-2 rounded-xl border bg-card p-4">
                <h3 className="flex items-center gap-2 text-sm font-semibold">
                  <Icon className="size-4 shrink-0 text-brand" aria-hidden />
                  {title}
                </h3>
                <p className="text-sm text-muted-foreground">{what}</p>
                <p className="rounded-lg bg-muted px-3 py-2 text-sm" dir="auto">“{prompt}”</p>
                <Button variant="outline" size="sm" className="mt-auto self-start" aria-label={`Start this chat: ${title}`} onClick={() => start(prompt)}>
                  Start this chat
                </Button>
              </article>
            ))}
          </div>
        </section>

        <section aria-labelledby="checks-title" className="space-y-3">
          <h2 id="checks-title" className="text-base font-semibold">What MIZAN checks</h2>
          <ul className="divide-y rounded-xl border bg-card">
            {CHECKS.map(({ name, what, where }) => (
              <li key={name} className="space-y-1 p-4">
                <p className="text-sm">
                  {what} <span className="text-muted-foreground">· {name}</span>
                </p>
                {where && (
                  <Link to={where.to} className="text-sm text-brand underline-offset-4 hover:underline">
                    {where.label}
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </section>
      </div>
    </div>
  );
}
