/**
 * PasswordInput — password field with show/hide toggle.
 */
import { useState } from "react";

interface PasswordInputProps {
  id?: string;
  ariaLabel?: string;
  value: string;
  onChange: (v: string) => void;
  placeholder?: string;
  className?: string;
  autoComplete?: string;
  /** The id of the text that explains the field (the password rule). */
  describedBy?: string;
}

export function PasswordInput({
  id,
  ariaLabel,
  value,
  onChange,
  placeholder,
  className = "form-input",
  autoComplete = "current-password",
  describedBy,
}: PasswordInputProps) {
  const [show, setShow] = useState(false);
  return (
    <div className="relative">
      <input
        id={id}
        aria-label={ariaLabel}
        aria-describedby={describedBy}
        className={`${className} pr-12`}
        type={show ? "text" : "password"}
        placeholder={placeholder}
        value={value}
        autoComplete={autoComplete}
        onChange={(e) => onChange(e.target.value)}
      />
      <button
        type="button"
        onClick={() => setShow((s) => !s)}
        className="absolute right-3 top-1/2 -translate-y-1/2 text-xs font-medium text-muted-foreground hover:text-foreground min-h-[44px] min-w-[44px] flex items-center justify-center"
        aria-label={show ? "Hide password" : "Show password"}
      >
        {show ? "Hide" : "Show"}
      </button>
    </div>
  );
}
