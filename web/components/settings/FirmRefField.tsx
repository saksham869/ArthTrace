"use client";

import type { Ref } from "react";
import { FIRM_EXAMPLE } from "@/lib/settings";

// The firm's own reference as a field: its label, a hint and, once the CA has tried to save it, what is wrong.
export default function FirmRefField({
  id,
  value,
  problem,
  onChange,
  ref,
}: {
  id: string;
  value: string;
  problem: string; // empty while there is nothing to show
  onChange: (value: string) => void;
  ref?: Ref<HTMLInputElement>;
}) {
  const hint = `${id}-hint`;
  const error = `${id}-error`;
  return (
    <div className="field firm-field">
      <label htmlFor={id}>Firm reference</label>
      <input
        ref={ref}
        id={id}
        type="text"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        aria-invalid={Boolean(problem)}
        aria-describedby={problem ? `${error} ${hint}` : hint}
        autoComplete="off"
        autoCapitalize="characters"
        spellCheck={false}
      />
      <span id={hint} className="hint">
        A short code for your firm, such as {FIRM_EXAMPLE}.
      </span>
      {problem ? (
        <span id={error} className="field-error">
          {problem}
        </span>
      ) : null}
    </div>
  );
}
