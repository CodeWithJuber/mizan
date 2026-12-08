/**
 * The editor's toolbar: headings, bold, italic, lists, quote, code, link, undo and
 * redo, and the AI actions on the selection (the same as the menu on a selection,
 * so they are reachable from the keyboard too). Every control has a name.
 */
import { useState, type ReactNode } from "react";
import { useEditorState, type Editor } from "@tiptap/react";
import {
  Bold, BookOpen, Code, Heading1, Heading2, Heading3, Italic, Link2, List, ListOrdered, Quote, Redo2, Sparkles, SquareCode, Undo2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import type { WritingAction } from "./api";
import { ACTIONS } from "./suggest";

/** A link may only point at the web or an email address (as the exported HTML allows). */
export const allowedLink = (url: string) => /^(https?:\/\/|mailto:)/i.test(url.trim());

function ToolButton({ label, pressed, disabled, onClick, children }: {
  label: string;
  pressed?: boolean;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Tooltip>
      <TooltipTrigger
        render={
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={label}
            aria-pressed={pressed}
            disabled={disabled}
            onClick={onClick}
            className="text-muted-foreground hover:text-foreground aria-pressed:bg-muted aria-pressed:text-foreground"
          />
        }
      >
        {children}
      </TooltipTrigger>
      <TooltipContent>{label}</TooltipContent>
    </Tooltip>
  );
}

function LinkDialog({ editor, open, onOpenChange }: { editor: Editor; open: boolean; onOpenChange: (open: boolean) => void }) {
  const [url, setUrl] = useState(() => String(editor.getAttributes("link").href ?? ""));
  const [error, setError] = useState("");
  const apply = () => {
    const target = url.trim();
    if (!target) {
      editor.chain().focus().extendMarkRange("link").unsetLink().run();
      onOpenChange(false);
      return;
    }
    if (!allowedLink(target)) {
      setError("Use a web address (https://…) or an email address (mailto:…)");
      return;
    }
    editor.chain().focus().extendMarkRange("link").setLink({ href: target }).run();
    onOpenChange(false);
  };
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Link</DialogTitle>
          <DialogDescription>Links the selected words. Leave it empty to remove the link.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-3"
          onSubmit={(event) => {
            event.preventDefault();
            apply();
          }}
        >
          <div className="space-y-1.5">
            <Label htmlFor="writing-link-url" className="text-xs text-muted-foreground">Address</Label>
            <Input
              id="writing-link-url"
              value={url}
              autoFocus
              placeholder="https://example.org/page"
              aria-invalid={Boolean(error)}
              aria-describedby={error ? "writing-link-error" : undefined}
              onChange={(event) => {
                setUrl(event.target.value);
                setError("");
              }}
            />
            {error && <p id="writing-link-error" role="alert" className="text-xs text-destructive">{error}</p>}
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Cancel</Button>
            <Button type="submit">Apply</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

/** The AI actions as a menu; disabled with the reason when the selection cannot be sent. */
export function AiMenu({ problem, busy, onAction, compact = false }: {
  problem: string | null;
  busy: boolean;
  onAction: (action: WritingAction) => void;
  compact?: boolean;
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger
        render={
          <Button type="button" variant={compact ? "default" : "outline"} size="sm" disabled={busy} aria-label="Ask MIZAN about the selection" />
        }
      >
        <Sparkles aria-hidden /> {busy ? "Working…" : "Ask MIZAN"}
      </DropdownMenuTrigger>
      <DropdownMenuContent className="w-64">
        <DropdownMenuLabel className="text-xs text-muted-foreground">{problem ?? "On the selected passage"}</DropdownMenuLabel>
        {ACTIONS.map((item) => (
          <DropdownMenuItem key={item.action} disabled={Boolean(problem)} onClick={() => onAction(item.action)}>
            <span className="flex-1">{item.label}</span>
            <span className="text-xs text-muted-foreground">{item.hint}</span>
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function EditorToolbar({ editor, problem, busy, onAction, onAyah }: {
  editor: Editor;
  problem: string | null;
  busy: boolean;
  onAction: (action: WritingAction) => void;
  onAyah: () => void;
}) {
  const [linking, setLinking] = useState(false);
  const state = useEditorState({
    editor,
    selector: ({ editor: current }) => ({
      h1: current.isActive("heading", { level: 1 }),
      h2: current.isActive("heading", { level: 2 }),
      h3: current.isActive("heading", { level: 3 }),
      bold: current.isActive("bold"),
      italic: current.isActive("italic"),
      bullet: current.isActive("bulletList"),
      ordered: current.isActive("orderedList"),
      quote: current.isActive("blockquote"),
      code: current.isActive("code"),
      codeBlock: current.isActive("codeBlock"),
      link: current.isActive("link"),
      undo: current.can().undo(),
      redo: current.can().redo(),
    }),
  });
  const chain = () => editor.chain().focus();
  return (
    <div role="toolbar" aria-label="Formatting" className="flex flex-wrap items-center gap-0.5 border-b border-border px-2 py-1">
      <ToolButton label="Heading 1" pressed={state.h1} onClick={() => chain().toggleHeading({ level: 1 }).run()}><Heading1 /></ToolButton>
      <ToolButton label="Heading 2" pressed={state.h2} onClick={() => chain().toggleHeading({ level: 2 }).run()}><Heading2 /></ToolButton>
      <ToolButton label="Heading 3" pressed={state.h3} onClick={() => chain().toggleHeading({ level: 3 }).run()}><Heading3 /></ToolButton>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <ToolButton label="Bold" pressed={state.bold} onClick={() => chain().toggleBold().run()}><Bold /></ToolButton>
      <ToolButton label="Italic" pressed={state.italic} onClick={() => chain().toggleItalic().run()}><Italic /></ToolButton>
      <ToolButton label="Code" pressed={state.code} onClick={() => chain().toggleCode().run()}><Code /></ToolButton>
      <ToolButton label="Link" pressed={state.link} onClick={() => setLinking(true)}><Link2 /></ToolButton>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <ToolButton label="Bulleted list" pressed={state.bullet} onClick={() => chain().toggleBulletList().run()}><List /></ToolButton>
      <ToolButton label="Numbered list" pressed={state.ordered} onClick={() => chain().toggleOrderedList().run()}><ListOrdered /></ToolButton>
      <ToolButton label="Quote" pressed={state.quote} onClick={() => chain().toggleBlockquote().run()}><Quote /></ToolButton>
      <ToolButton label="Code block" pressed={state.codeBlock} onClick={() => chain().toggleCodeBlock().run()}><SquareCode /></ToolButton>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <ToolButton label="Undo" disabled={!state.undo} onClick={() => chain().undo().run()}><Undo2 /></ToolButton>
      <ToolButton label="Redo" disabled={!state.redo} onClick={() => chain().redo().run()}><Redo2 /></ToolButton>
      <span className="mx-1 h-5 w-px bg-border" aria-hidden />
      <ToolButton label="Insert an ayah" onClick={onAyah}><BookOpen /></ToolButton>
      <div className="ml-auto">
        <AiMenu problem={problem} busy={busy} onAction={onAction} />
      </div>
      {linking && <LinkDialog editor={editor} open onOpenChange={setLinking} />}
    </div>
  );
}
