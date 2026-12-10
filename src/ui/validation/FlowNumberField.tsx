import { useState } from "react";

type NativeNumber = {
  value: string;
  valueAsNumber: number;
  validity: Pick<ValidityState, "valid">;
};
type NumberDraft = { raw: string; base: number; invalid: boolean };

export function validFlowNumber(input: NativeNumber): number | null {
  return input.value !== "" &&
    input.validity.valid &&
    Number.isFinite(input.valueAsNumber)
    ? input.valueAsNumber
    : null;
}

export function focusInvalidFlowNumber(form: HTMLFormElement | null) {
  const input = form?.querySelector<HTMLInputElement>(
    "input[data-flow-number-draft-invalid]",
  );
  if (!input) return false;
  input.focus();
  input.reportValidity();
  return true;
}

export function FlowNumberField({
  value,
  change,
  min,
  max,
  step,
}: {
  value: number;
  change: (value: number) => void;
  min: number;
  max?: number;
  step?: number;
}) {
  const [draft, setDraft] = useState<NumberDraft | null>(null);
  const local = draft?.base === value ? draft : null;
  if (draft && !local) setDraft(null);
  return (
    <input
      type="number"
      required
      min={min}
      max={max}
      step={step}
      value={local?.raw ?? String(value)}
      data-flow-number-draft-invalid={local?.invalid || undefined}
      onChange={(event) => {
        const input = event.currentTarget;
        const next = validFlowNumber(input);
        // Keep incomplete input visible; do not convert empty to zero or
        // sneak a previously valid value into the advanced JSON editor.
        setDraft({
          raw: input.value,
          base: next ?? value,
          invalid: next === null,
        });
        if (next !== null && next !== value) change(next);
      }}
    />
  );
}
