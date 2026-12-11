/**
 * Settings → Personal (docs/my-knowledge.md): what MIZAN should know about you and how it
 * should answer. They join your chats and your agents after MIZAN's own rules and its
 * scripture rules, never above them, and an agent's own persona comes after them. An
 * instruction that tries to set those rules aside is refused with the reason.
 */
import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { addToast } from "../components/Toast";
import { instructionsApi, type Instructions } from "../features/context/api";

const KEY = ["my-instructions"] as const;

function Field({ id, label, hint, value, max, onChange }: {
  id: string;
  label: string;
  hint: string;
  value: string;
  max: number;
  onChange: (value: string) => void;
}) {
  return (
    <div className="space-y-1.5">
      <label htmlFor={id} className="text-sm font-medium">{label}</label>
      <p id={`${id}-hint`} className="text-xs text-muted-foreground">{hint}</p>
      <Textarea
        id={id}
        dir="auto"
        rows={5}
        value={value}
        maxLength={max}
        aria-describedby={`${id}-hint ${id}-count`}
        onChange={(event) => onChange(event.target.value)}
      />
      <p id={`${id}-count`} className="text-end text-xs text-muted-foreground">{value.length} / {max}</p>
    </div>
  );
}

function InstructionsForm({ kept }: { kept: Instructions }) {
  const queryClient = useQueryClient();
  const [about, setAbout] = useState(kept.about);
  const [style, setStyle] = useState(kept.style);
  const [enabled, setEnabled] = useState(kept.enabled);
  const [saving, setSaving] = useState(false);
  const [refusal, setRefusal] = useState("");
  const changed = about !== kept.about || style !== kept.style || enabled !== kept.enabled;

  const save = async () => {
    setSaving(true);
    setRefusal("");
    try {
      const saved = await instructionsApi.save({ about, style, enabled });
      queryClient.setQueryData(KEY, saved);
      addToast({ type: "success", title: "Your instructions are saved" });
    } catch (exc) {
      setRefusal(exc instanceof Error ? exc.message : "Network error");
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="space-y-5"
      onSubmit={(event) => {
        event.preventDefault();
        void save();
      }}
    >
      <Field
        id="personal-about"
        label="What should MIZAN know about you?"
        hint="Your work, where you live, what you are learning, anything that helps it answer you well."
        value={about}
        max={kept.max_chars}
        onChange={setAbout}
      />
      <Field
        id="personal-style"
        label="How should MIZAN answer?"
        hint="Length, tone, language, format: for example short answers, plain words, or always show the steps."
        value={style}
        max={kept.max_chars}
        onChange={setStyle}
      />
      <div className="flex items-center gap-3">
        <Switch id="personal-on" checked={enabled} onCheckedChange={setEnabled} aria-label="Use my instructions" />
        <label htmlFor="personal-on" className="text-sm">Use my instructions</label>
      </div>
      {refusal && <p role="alert" className="text-sm text-destructive">{refusal}</p>}
      <Button type="submit" disabled={!changed || saving}>{saving ? "Saving…" : "Save"}</Button>
    </form>
  );
}

export default function PersonalPage() {
  const loaded = useQuery({ queryKey: KEY, queryFn: instructionsApi.get });
  return (
    <div className="page-body max-w-2xl space-y-5">
      <p className="page-description">
        Tell MIZAN once who you are and how you like answers, and it remembers in every chat and with every agent of
        yours. They are read after MIZAN's own rules and its rules for the Quran and hadith, never above them, and an
        agent's own persona comes after them. They are not used in a chat you mark stateless.
      </p>
      {loaded.isLoading && <p className="text-sm text-muted-foreground" aria-live="polite">Loading…</p>}
      {loaded.isError && (
        <p role="alert" className="text-sm text-muted-foreground">
          Your instructions could not be loaded.{" "}
          <button type="button" className="underline" onClick={() => void loaded.refetch()}>Try again</button>
        </p>
      )}
      {loaded.data && <InstructionsForm key={loaded.data.updated ?? "new"} kept={loaded.data} />}
    </div>
  );
}
