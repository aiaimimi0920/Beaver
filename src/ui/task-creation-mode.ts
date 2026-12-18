export type TaskCreationMode = "code" | "review" | "asset";

export interface TaskCreationPreset {
  text: string;
  readOnly?: true;
  nativeMusic?: true;
}

export function applyTaskCreationPreset(
  mode: TaskCreationMode,
  prompt: string,
  preset: TaskCreationPreset,
  standardPresets: readonly TaskCreationPreset[],
): { mode: TaskCreationMode; prompt: string } {
  if (!preset.readOnly)
    return {
      mode: mode === "asset" && !preset.nativeMusic ? "asset" : "code",
      prompt: preset.text,
    };
  // Choosing read-only is explicit, but it need not discard a handwritten
  // goal. Only replace an empty goal or an unmodified standard template.
  const keepPrompt =
    prompt.trim().length > 0 &&
    !standardPresets.some((item) => item.text === prompt);
  return { mode: "review", prompt: keepPrompt ? prompt : preset.text };
}

export function taskExecutionForMode(
  mode: TaskCreationMode,
  split: boolean,
): { capability: "code" | "review"; decompose: boolean; assetTask?: true } {
  if (mode === "review") return { capability: "review", decompose: false };
  if (mode === "asset")
    return { capability: "code", decompose: false, assetTask: true };
  return { capability: "code", decompose: split };
}
