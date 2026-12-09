import { useState } from "react";
import type { Evidence, Selection, ValidationRun } from "./types";

type Range = [number, number];
type RawRange = [string, string];
type Draft = { identity: string; committed: Range; raw: RawRange };
type Bounds = Pick<Evidence, "start" | "end">;

function seconds(text: string) {
  const raw = text.trim();
  if (!/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$/u.test(raw))
    return Number.NaN;
  return Number(raw);
}

export function parseFeedbackVideoRange(
  raw: RawRange,
  bounds: Bounds,
): Range | null {
  const start = seconds(raw[0]),
    end = seconds(raw[1]);
  return Number.isFinite(bounds.start) &&
    Number.isFinite(bounds.end) &&
    Number.isFinite(start) &&
    Number.isFinite(end) &&
    start >= bounds.start &&
    end <= bounds.end &&
    start <= end
    ? [start, end]
    : null;
}

function sameRange(left: Range, right: Range) {
  return left[0] === right[0] && left[1] === right[1];
}

export function useFeedbackVideoRange(
  run: Pick<ValidationRun, "projectId" | "id" | "snapshotId">,
  media: Evidence | undefined,
  selection: Selection,
  change: (selection: Selection) => void,
) {
  const [draft, setDraft] = useState<Draft | null>(null);
  const video = media?.kind === "video" ? media : null;
  const range: Range = selection.range ?? [video?.start ?? 0, video?.end ?? 0];
  const identity = video
    ? JSON.stringify([
        run.projectId,
        run.id,
        run.snapshotId,
        video.id,
        video.sha256,
        video.start,
        video.end,
      ])
    : "";
  const current =
    draft && draft.identity === identity && sameRange(draft.committed, range)
      ? draft
      : null;
  if (draft && !current) setDraft(null);
  const raw: RawRange = current?.raw ?? [String(range[0]), String(range[1])];
  const parsed = video ? parseFeedbackVideoRange(raw, video) : null;
  const invalid = video
    ? !parsed || !sameRange(parsed, range)
    : selection.range != null;
  const edit = (index: 0 | 1, text: string) => {
    if (!video) return;
    const next: RawRange = [...raw];
    next[index] = text;
    const valid = parseFeedbackVideoRange(next, video);
    setDraft({ identity, committed: valid ?? range, raw: next });
    if (valid && !sameRange(valid, range))
      change({ ...selection, range: valid });
  };
  return { range, raw, invalid, edit };
}
