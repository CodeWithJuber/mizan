/**
 * The message box. Everything that is not the message lives behind "+" and
 * shows as a small removable chip only when it differs from the default:
 * deep research, the permission mode, debug compare, a model for the next
 * message (picked from the providers' models), an attached project. The plug
 * beside "+" switches this chat's connectors. "/" opens commands and the
 * person's skills; images can be pasted or dropped.
 */
import { pasteTracker } from "../../utils/pasteMarks";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowUp, Bug, CircleCheck, FolderCode, Globe, ImagePlus, Plus, ShieldCheck, Sparkles, Square, Telescope, X,
} from "lucide-react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Command, CommandEmpty, CommandGroup, CommandItem, CommandList } from "@/components/ui/command";
import { Switch } from "@/components/ui/switch";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { Label } from "@/components/ui/label";
import { ChatAttachments } from "../../components/ChatAttachments";
import { VoiceInput } from "../../components/VoiceInput";
import { PERMISSION_LABELS } from "../../components/PermissionModeSwitch";
import { addToast } from "../../components/Toast";
import {
  AUDIO_TYPES, DOCUMENT_EXTENSIONS, DOCUMENT_TYPES, IMAGE_TYPES, MAX_FILE_BYTES, attachmentKind, mergeAttachments,
} from "../../utils/chatDocuments";
import { useApi } from "../../hooks/useApi";
import { withHeard } from "../../utils/voice.ts";
import { CHAT_INPUT_LIMIT } from "../../utils/chatRecovery.ts";
import { allowedLabel, PERMISSION_MODES, SITE_GRANT, type PermissionMode } from "../../utils/agentActivity";
import { agentStarterPrompts } from "../../utils/agentSettings.ts";
import { useSelectedAgent } from "../agents/agents";
import { ConnectorMenu } from "../connectors/ConnectorMenuButton";
import { LazyModelPicker } from "../models/LazyModelPicker";
import { type SteerPriority, useChatActions, useChatState } from "./ChatProvider";
import { PlanApproval, useAllowedAlways } from "./ChatControls";

const COMMANDS = [
  { name: "/help", description: "Show available commands" },
  { name: "/status", description: "Show system status" },
  { name: "/new", description: "Start a new chat" },
  { name: "/reset", description: "Reset agent state" },
  { name: "/model", description: "Switch AI model (e.g. /model claude-opus-5-5)" },
  { name: "/agents", description: "List available agents" },
  { name: "/compact", description: "Summarize older messages to save context" },
  { name: "/web_search", description: "Search the web for the rest of the message" },
];


interface Skill {
  name: string;
  description?: string;
  enabled?: boolean;
}

function Chip({ icon: Icon, label, onRemove, to, onClick, title }: {
  icon: typeof Plus;
  label: string;
  onRemove?: () => void;
  to?: string;
  onClick?: () => void;
  title?: string;
}) {
  return (
    <span title={title} className={cn("inline-flex h-7 items-center gap-1.5 rounded-full border bg-background pl-2.5 text-xs text-muted-foreground", onRemove ? "pr-0.5" : "pr-2.5")}>
      <Icon className="size-3.5 text-brand" aria-hidden />
      {to ? <Link to={to} className="hover:text-foreground hover:underline">{label}</Link>
        : onClick ? <button type="button" onClick={onClick} className="rounded hover:text-foreground hover:underline focus-ring">{label}</button>
          : <span>{label}</span>}
      {onRemove && (
        <button
          type="button"
          onClick={onRemove}
          aria-label={`Remove ${label}`}
          className="inline-flex size-6 items-center justify-center rounded-full hover:bg-muted hover:text-foreground"
        >
          <X className="size-3" />
        </button>
      )}
    </span>
  );
}

/** What words sent while a run works do (server: agents/steering.py). */
const STEER_CHOICES: { priority: SteerPriority; label: string; hint: string }[] = [
  { priority: "next", label: "Next (Enter)", hint: "Joins this run before its next step" },
  { priority: "now", label: "Now", hint: "Stops this run, then sends" },
  { priority: "later", label: "Later", hint: "Sends when this run finishes" },
];

export function Composer() {
  const state = useChatState();
  const actions = useChatActions();
  const api = useApi();
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const [menuOpen, setMenuOpen] = useState(false);
  const [steerOpen, setSteerOpen] = useState(false);
  const [slashIndex, setSlashIndex] = useState(0);
  const [slashDismissed, setSlashDismissed] = useState(false);
  const [dragging, setDragging] = useState(false);
  const { input, streaming, attachedFiles, recovery } = state;
  // A new chat with an agent that has starter prompts offers them, one tap each.
  const agent = useSelectedAgent();
  const starters = state.messages.length === 0 && !streaming && !state.historyLoading ? agentStarterPrompts(agent) : [];
  const { allowed, revoke } = useAllowedAlways();

  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    const onBeforeInput = (event: Event) => pasteTracker.input((event as InputEvent).inputType ?? "");
    element.addEventListener("beforeinput", onBeforeInput);
    return () => element.removeEventListener("beforeinput", onBeforeInput);
  }, []);

  useEffect(() => {
    actions.registerComposer(textareaRef.current);
    return () => actions.registerComposer(null);
  }, [actions]);

  // An empty box starts a message afresh: nothing pasted or put in by the app is left over.
  useEffect(() => {
    if (input === "") pasteTracker.reset();
  }, [input]);

  // Keep the box sized to its text (up to a limit) whoever changes it.
  useEffect(() => {
    const element = textareaRef.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 240)}px`;
  }, [input]);

  const { data: skills = [] } = useQuery({
    queryKey: ["agent-skills"],
    staleTime: 5 * 60_000,
    queryFn: async () => ((await api.get("/agent-skills")).skills as Skill[] | undefined) ?? [],
  });

  const slashWord = input.startsWith("/") && !input.includes(" ") && !input.includes("\n") ? input.toLowerCase() : null;
  const slashItems = useMemo(() => {
    if (slashWord === null) return [];
    const commands = COMMANDS.filter((command) => command.name.startsWith(slashWord));
    const skillItems = skills
      .filter((skill) => skill.enabled !== false && `/${skill.name}`.toLowerCase().startsWith(slashWord))
      .map((skill) => ({ name: `/${skill.name}`, description: skill.description ?? "Skill", skill: true }));
    return [...commands.map((command) => ({ ...command, skill: false })), ...skillItems].slice(0, 12);
  }, [slashWord, skills]);
  const slashOpen = slashItems.length > 0 && !slashDismissed;
  useEffect(() => {
    setSlashIndex(0);
    if (slashWord === null) setSlashDismissed(false);
  }, [slashWord]);

  const addFiles = (files: File[]) => {
    const accepted: File[] = [];
    for (const file of files) {
      const kind = attachmentKind(file);
      if (kind === "office") {
        addToast({
          type: "warning",
          title: `MIZAN cannot read ${file.name} yet`,
          description: "Word, Excel and PowerPoint files are not read yet. Save it as PDF, or paste its text into the message.",
        });
        continue;
      }
      if (kind === "unknown" || file.size > MAX_FILE_BYTES) {
        addToast({ type: "warning", title: "Choose an image, a PDF, text, Markdown or CSV file, or audio, under 10 MB" });
        continue;
      }
      accepted.push(file);
    }
    if (!accepted.length) return;
    // Audio goes alone over the media connection; images and documents go up to four of
    // each, within what one request can carry.
    const { files: kept, notes } = mergeAttachments(attachedFiles, accepted);
    for (const note of notes) addToast({ type: "info", title: note });
    actions.setAttachedFiles(kept);
  };

  const pickSlash = (name: string) => {
    actions.setInput(`${name} `);
    setSlashDismissed(true);
    textareaRef.current?.focus();
  };

  const hasSendable = input.trim().length > 0 || attachedFiles.length > 0;
  const overLimit = input.length > CHAT_INPUT_LIMIT;
  const costUnconfirmed = state.agentMode === "deep_research" && !state.deepResearchConfirmed;
  const sendDisabled = !hasSendable || recovery.blocked || overLimit || costUnconfirmed;
  const sendTitle = recovery.blocked
    ? "Check the previous run before sending"
    : overLimit ? `Messages are limited to ${CHAT_INPUT_LIMIT.toLocaleString()} characters`
      : costUnconfirmed ? "Confirm the deep research cost in + before sending"
        : hasSendable ? "Send message" : "Type a message to send";

  const chips = [
    state.agentMode === "deep_research" && (
      <Chip key="deep" icon={Telescope} label={state.deepResearchConfirmed ? "Deep research" : "Deep research · confirm cost in +"}
        onRemove={() => actions.setAgentMode("single")} />
    ),
    // How much MIZAN may do on its own is always shown, the default (Full auto) included.
    <Chip key="mode" icon={ShieldCheck}
      label={`${PERMISSION_LABELS[state.permissionMode].title}${state.permissionSource === "agent" ? " · set by the agent" : state.permissionSource === "project" ? " · the project's default" : ""}`}
      title={`What MIZAN may do without asking: ${PERMISSION_LABELS[state.permissionMode].hint}. Change it in +.`}
      onClick={streaming ? undefined : () => setMenuOpen(true)}
      onRemove={state.permissionMode !== state.defaultPermissionMode ? actions.resetPermissionMode : undefined} />,
    state.debugAllowed && state.debugOn && (
      <Chip key="debug" icon={Bug} label="Debug compare" onRemove={actions.toggleDebug} />
    ),
    state.chatModelOverride && (
      <Chip key="model" icon={Sparkles} label={state.chatModelOverride} onRemove={() => actions.setChatModelOverride("")} />
    ),
    state.workspaceId && (
      <Chip key="project" icon={FolderCode} label="Project attached" to={`/code/${encodeURIComponent(state.workspaceId)}`}
        onRemove={() => actions.selectWorkspace("")} />
    ),
    ...allowed.map((item) => (
      <Chip key={`always-${item.tool}`} icon={item.tool.startsWith(SITE_GRANT) ? Globe : CircleCheck}
        label={`Always: ${allowedLabel(item.tool)}`} onRemove={() => void revoke(item.tool)} />
    )),
  ].filter(Boolean);

  return (
    <div className="bg-background px-3 pb-3 pt-1 sm:px-4 sm:pb-4">
      <div className="mx-auto max-w-3xl">
        <PlanApproval />
        {starters.length > 0 && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            <span className="sr-only">Starter prompts from {agent?.name ?? "the agent"}:</span>
            {starters.map((prompt) => (
              <button
                key={prompt}
                type="button"
                title={prompt}
                onClick={() => {
                  actions.setInput(prompt);
                  textareaRef.current?.focus();
                }}
                className="inline-flex max-w-full items-center gap-1.5 rounded-full border bg-card px-3 py-1.5 text-left text-xs text-foreground transition-colors hover:border-ring/60 hover:bg-accent/50 focus-visible:outline-none focus-visible:ring-3 focus-visible:ring-ring/50"
              >
                <Sparkles className="size-3.5 shrink-0 text-brand" />
                <span className="truncate">{prompt}</span>
              </button>
            ))}
          </div>
        )}
        {state.steerQueue.length > 0 && (
          <div className="mb-2 rounded-xl border bg-card px-3 py-2">
            <p className="text-xs font-medium text-muted-foreground" aria-live="polite">
              {state.steerQueue.length === 1 ? "1 message waits for this run" : `${state.steerQueue.length} messages wait for this run`}
            </p>
            <ul className="mt-1 space-y-0.5">
              {state.steerQueue.map((item) => (
                <li key={item.id} className="flex min-h-7 items-center gap-2 text-sm">
                  <span className="min-w-0 flex-1 truncate" dir="auto">{item.content}</span>
                  {item.inRun ? (
                    <span className="shrink-0 text-xs text-muted-foreground">Added to the run</span>
                  ) : (
                    <Button variant="ghost" size="icon-xs" aria-label={`Remove the waiting message "${item.content.slice(0, 40)}"`}
                      onClick={() => actions.removeQueued(item.id)}>
                      <X />
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          </div>
        )}
        {chips.length > 0 && <div className="mb-2 flex flex-wrap gap-1.5">{chips}</div>}

        <div
          className={cn(
            "relative rounded-2xl border bg-card shadow-xs transition-colors focus-within:border-ring/70 focus-within:ring-3 focus-within:ring-ring/15",
            dragging && "border-ring ring-3 ring-ring/25",
          )}
          onDragOver={(event) => {
            if (event.dataTransfer.types.includes("Files")) {
              event.preventDefault();
              setDragging(true);
            }
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault();
            setDragging(false);
            addFiles(Array.from(event.dataTransfer.files));
          }}
        >
          {slashOpen && (
            <div className="absolute inset-x-0 bottom-full z-30 mb-2 overflow-hidden rounded-xl border bg-popover shadow-lg">
              <Command shouldFilter={false} value={slashItems[slashIndex]?.name} className="rounded-xl">
                <CommandList className="max-h-72">
                  <CommandEmpty>No command</CommandEmpty>
                  <CommandGroup heading="Commands and skills">
                    {slashItems.map((item) => (
                      <CommandItem key={item.name} value={item.name} onSelect={() => pickSlash(item.name)}
                        onMouseEnter={() => setSlashIndex(slashItems.indexOf(item))}>
                        {item.skill ? <Sparkles className="text-brand" /> : <span className="w-4 text-center font-mono text-brand">/</span>}
                        <span className="font-mono text-sm">{item.name}</span>
                        <span className="ml-2 truncate text-xs text-muted-foreground">{item.description}</span>
                      </CommandItem>
                    ))}
                  </CommandGroup>
                </CommandList>
              </Command>
            </div>
          )}

          {attachedFiles.length > 0 && (
            <div className="px-3 pt-3">
              <ChatAttachments
                files={attachedFiles}
                onRemove={(index) => actions.setAttachedFiles((previous) => previous.filter((_, i) => i !== index))}
              />
            </div>
          )}

          <textarea
            ref={textareaRef}
            dir="auto"
            rows={1}
            value={input}
            placeholder="Message MIZAN…"
            aria-label="Message MIZAN"
            className="block max-h-60 min-h-[52px] w-full resize-none bg-transparent px-4 pb-1 pt-3.5 text-[15px] leading-relaxed text-foreground outline-none placeholder:text-muted-foreground"
            onChange={(event) => {
              // What the box held before this edit lets the tracker see words nobody typed here.
              pasteTracker.edited(input, event.target.value);
              actions.setInput(event.target.value);
            }}
            onPaste={(event) => {
              const files = Array.from(event.clipboardData.files).filter((file) => file.type.startsWith("image/"));
              if (files.length) {
                event.preventDefault();
                addFiles(files);
                return;
              }
              // Pasted words are outside text for the server's composed-address rule.
              pasteTracker.paste(event.clipboardData.getData("text/plain"));
            }}
            onDrop={(event) => {
              pasteTracker.paste(event.dataTransfer.getData("text/plain"));
            }}
            onKeyDown={(event) => {
              if (slashOpen) {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  setSlashIndex((index) => (index + 1) % slashItems.length);
                  return;
                }
                if (event.key === "ArrowUp") {
                  event.preventDefault();
                  setSlashIndex((index) => (index - 1 + slashItems.length) % slashItems.length);
                  return;
                }
                if (event.key === "Tab" || (event.key === "Enter" && !event.shiftKey)) {
                  event.preventDefault();
                  pickSlash(slashItems[slashIndex].name);
                  return;
                }
                if (event.key === "Escape") {
                  event.preventDefault();
                  setSlashDismissed(true);
                  return;
                }
              }
              // Esc while an input method composes a word closes its suggestions, as Enter
              // there picks one: neither stops nor sends.
              if (event.key === "Escape" && streaming && !event.nativeEvent.isComposing) {
                event.preventDefault();
                actions.stopGeneration();
                return;
              }
              if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
                event.preventDefault();
                // While a run works, Enter adds the words to it (steering, "next").
                if (streaming) {
                  if (input.trim()) void actions.steerMessage("next");
                } else if (!sendDisabled) void actions.sendMessage();
              }
            }}
          />

          <div className="flex items-center gap-1 px-2 pb-2">
            <Popover open={menuOpen} onOpenChange={setMenuOpen}>
              <PopoverTrigger
                render={<Button variant="ghost" size="icon" aria-label="Attach and options" className="rounded-full text-muted-foreground" />}
              >
                <Plus />
              </PopoverTrigger>
              <PopoverContent side="top" align="start" aria-label="Attach and options"
                className="max-h-(--available-height) w-80 overflow-y-auto p-0">
                <div className="p-1">
                  <button
                    type="button"
                    className="flex w-full items-center gap-2.5 rounded-md px-2 py-2 text-left text-sm hover:bg-muted"
                    onClick={() => {
                      setMenuOpen(false);
                      fileRef.current?.click();
                    }}
                  >
                    <ImagePlus className="size-4 text-muted-foreground" /> Attach images, documents or audio
                  </button>
                  <button
                    type="button"
                    className="flex w-full items-center gap-2.5 rounded-md px-2 py-2 text-left text-sm hover:bg-muted"
                    onClick={() => {
                      setMenuOpen(false);
                      actions.setInput((previous) => (previous.startsWith("/web_search") ? previous : `/web_search ${previous}`));
                      textareaRef.current?.focus();
                    }}
                  >
                    <Globe className="size-4 text-muted-foreground" /> Search the web
                  </button>
                </div>
                <div className="space-y-2 border-t p-3">
                  <div className="flex items-center justify-between gap-3">
                    <Label htmlFor="deep-research" className="flex items-center gap-2 font-normal">
                      <Telescope className="size-4 text-muted-foreground" /> Deep research
                    </Label>
                    <Switch
                      id="deep-research"
                      checked={state.agentMode === "deep_research"}
                      disabled={streaming}
                      onCheckedChange={(checked) => actions.setAgentMode(checked ? "deep_research" : "single")}
                    />
                  </div>
                  {state.agentMode === "deep_research" && (
                    <label className="flex cursor-pointer items-start gap-2 rounded-md bg-muted/60 p-2 text-xs text-muted-foreground">
                      <input
                        type="checkbox"
                        checked={state.deepResearchConfirmed}
                        onChange={(event) => actions.setDeepResearchConfirmed(event.target.checked)}
                        className="mt-0.5 accent-(--primary)"
                      />
                      <span>
                        Splits your question into angles. A read-only helper researches each one, and your agent
                        answers from their reports, with the sources listed under the answer. Costs more than a normal
                        reply. I confirm this request.
                      </span>
                    </label>
                  )}
                </div>
                <div className="space-y-2 border-t p-3">
                  <p className="text-xs font-medium text-muted-foreground">What MIZAN may do without asking</p>
                  <RadioGroup
                    value={state.permissionMode}
                    onValueChange={(value) => {
                      actions.setPermissionMode(value as PermissionMode);
                    }}
                    disabled={streaming}
                    className="gap-1.5"
                  >
                    {PERMISSION_MODES.map((mode) => (
                      <label key={mode} className="flex cursor-pointer items-start gap-2 rounded-md p-1 hover:bg-muted/60">
                        <RadioGroupItem value={mode} className="mt-0.5" />
                        <span className="min-w-0">
                          <span className="block text-sm">{PERMISSION_LABELS[mode].title}</span>
                          <span className="block text-xs text-muted-foreground">{PERMISSION_LABELS[mode].hint}</span>
                        </span>
                      </label>
                    ))}
                  </RadioGroup>
                </div>
                <div className="space-y-2 border-t p-3">
                  {/* With a project the server fills in its default model first (api/main.py). */}
                  <LazyModelPicker idPrefix="composer-model" value={state.chatModelOverride}
                    onChange={actions.setChatModelOverride}
                    ownModel={state.workspaceId ? "the project's, else the agent's" : agent?.model} />
                  {state.debugAllowed && (
                    <div className="flex items-center justify-between gap-3 pt-1">
                      <Label htmlFor="debug-compare" className="flex items-center gap-2 font-normal">
                        <Bug className="size-4 text-muted-foreground" /> Debug compare
                      </Label>
                      <Switch id="debug-compare" checked={state.debugOn} onCheckedChange={actions.toggleDebug} />
                    </div>
                  )}
                </div>
              </PopoverContent>
            </Popover>
            {/* A chat exists on the server from its first message. */}
            <ConnectorMenu chatId={state.messages.length > 0 ? state.sessionId : null} />
            <input
              ref={fileRef}
              type="file"
              multiple
              accept={[...IMAGE_TYPES, ...DOCUMENT_TYPES, ...DOCUMENT_EXTENSIONS, ...AUDIO_TYPES].join(",")}
              className="hidden"
              onChange={(event) => {
                addFiles(Array.from(event.target.files ?? []));
                event.target.value = "";
              }}
            />

            <div className="flex-1" />
            {overLimit && (
              <span role="alert" className="mr-1 text-xs text-destructive">
                {input.length.toLocaleString()} / {CHAT_INPUT_LIMIT.toLocaleString()}
              </span>
            )}
            <VoiceInput
              sessionId={state.sessionId}
              disabled={streaming}
              onHeard={(words) => {
                actions.setInput((previous) => withHeard(previous, words));
                textareaRef.current?.focus();
              }}
            />
            {streaming ? (
              <>
                {input.trim() && (
                  <Popover open={steerOpen} onOpenChange={setSteerOpen}>
                    <PopoverTrigger
                      render={<Button size="sm" variant="outline" className="rounded-full" aria-label="Send while MIZAN works" />}
                    >
                      Send…
                    </PopoverTrigger>
                    <PopoverContent align="end" className="w-64 p-1">
                      {STEER_CHOICES.map((choice) => (
                        <button
                          key={choice.priority}
                          type="button"
                          className="focus-ring block w-full rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
                          onClick={() => {
                            setSteerOpen(false);
                            void actions.steerMessage(choice.priority);
                          }}
                        >
                          <span className="font-medium">{choice.label}</span>
                          <span className="block text-xs text-muted-foreground">{choice.hint}</span>
                        </button>
                      ))}
                    </PopoverContent>
                  </Popover>
                )}
                <Button size="sm" className="rounded-full bg-foreground px-3 text-background hover:bg-foreground/85"
                  onClick={actions.stopGeneration} title="Stop the run (Esc)">
                  <Square className="size-3 fill-current" aria-hidden /> Stop
                </Button>
              </>
            ) : (
              <Button size="icon" className="rounded-full" disabled={sendDisabled}
                onClick={() => void actions.sendMessage()} aria-label="Send message" title={sendTitle}>
                <ArrowUp />
              </Button>
            )}
          </div>
        </div>
        {/* While a run works the hint says what Enter does now, on a phone too. */}
        <p className={cn("mt-1.5 text-center text-xs text-muted-foreground", !streaming && "hidden sm:block")}>
          {streaming
            ? "Enter adds your words to the run that is working · Send… for now or later · Esc stops it"
            : "Enter to send · Shift+Enter for a new line · / for commands · MIZAN can be wrong; check what matters."}
        </p>
      </div>
    </div>
  );
}
