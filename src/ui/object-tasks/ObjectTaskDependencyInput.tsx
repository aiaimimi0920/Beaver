import { useState } from "react";

export function parseObjectTaskDependencyInput(text: string): string[] {
  return text
    .split(/[,，]/u)
    .map((id) => id.trim())
    .filter(Boolean);
}

export function ObjectTaskDependencyInput({
  ids,
  onChange,
}: {
  ids: readonly string[];
  onChange: (ids: string[]) => void;
}) {
  const canonical = ids.join(", ");
  const [edit, setEdit] = useState<{ text: string; echo: string } | null>(null);
  const currentEdit = edit?.echo === canonical ? edit : null;
  // Keep spacing/separators while typing; drop it when authoritative IDs change.
  if (edit && !currentEdit) setEdit(null);
  return (
    <label>
      依赖任务 ID（逗号分隔）
      <input
        value={currentEdit?.text ?? canonical}
        spellCheck={false}
        onChange={(event) => {
          const text = event.currentTarget.value;
          const next = parseObjectTaskDependencyInput(text);
          const echo = next.join(", ");
          setEdit({ text, echo });
          if (echo !== canonical) onChange(next);
        }}
        onBlur={() => setEdit(null)}
      />
    </label>
  );
}
