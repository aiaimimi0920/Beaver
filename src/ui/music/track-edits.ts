import {
  draftSource,
  editDraft,
  initialPerformance,
  type Edit,
} from "./draft-edit";
import { performanceControls, track, type Track } from "./performance-controls";
import { studioControls } from "./studio-controls";
import type { Mode } from "./audition";

export type TrackChange =
  | { add: Track }
  | { index: number; update: Track }
  | { index: number; remove: true; allowReseed: boolean };

export function trackPanel(source: string) {
  const score = studioControls(source);
  if (!score) return;
  const raw = JSON.parse(source);
  const data = performanceControls(source);
  if (
    !Array.isArray(raw.bars) ||
    !raw.bars.length ||
    raw.bars.length > 32 ||
    (!data && "performance" in raw)
  )
    return;
  const voices = score.studio.instruments.map((v) => v.id);
  const tracks = data?.tracks ?? [];
  if (
    new Set(voices).size !== voices.length ||
    tracks.some((t) => !voices.includes(t.voice))
  )
    return;
  return {
    voices,
    tracks,
    first: !data,
    sections: data?.sections.map((s) => s.name) ?? ["main"],
    timeline: data?.timeline ?? Array<string>(raw.bars.length).fill("main"),
    silent: data?.intensity === 0 || data?.mixer?.music === 0,
  };
}
export type TrackPanel = NonNullable<ReturnType<typeof trackPanel>>;

export function shiftedVariations(tracks: Track[], index: number) {
  return tracks.flatMap((t, i) =>
    i > index && t.variation !== "fixed" ? [i + 1] : [],
  );
}

function checkTrack(panel: TrackPanel, entry: Track) {
  if (entry.pulses * entry.length > 32)
    throw new Error("起音数 × 音长不能超过 32 格。");
  if (
    !track.safeParse(entry).success ||
    !panel.voices.includes(entry.voice) ||
    (entry.section !== "all" && !panel.sections.includes(entry.section))
  )
    throw new Error("请检查附加轨的乐器、乐段和演奏参数。");
}

function plan(panel: TrackPanel, rows: Track[], op: TrackChange) {
  if ("add" in op) {
    if (rows.length >= 6) throw new Error("最多 6 条附加轨。");
    checkTrack(panel, op.add);
    rows.push(op.add);
    return [{ addTrack: op.add }];
  }
  const { index } = op;
  const expected = rows[index];
  if (!Number.isInteger(index) || !expected)
    throw new Error("附加轨位置无效。");
  if ("remove" in op) {
    if (shiftedVariations(rows, index).length && !op.allowReseed)
      throw new Error("请先确认后续附加轨的变奏种子会改变。");
    rows.splice(index, 1);
    return [{ removeTrack: { index, expected, allowReseed: op.allowReseed } }];
  }
  const next = op.update;
  checkTrack(panel, next);
  rows[index] = next;
  return (Object.keys(next) as (keyof Track)[])
    .filter(
      (key) => JSON.stringify(next[key]) !== JSON.stringify(expected[key]),
    )
    .map((key) => ({
      target: "/performance/tracks/" + index + "/" + key,
      value: next[key],
    }));
}

export async function editTrack(source: string, op: TrackChange, edit: Edit) {
  const panel = trackPanel(source);
  if (!panel) throw new Error("请先检查 v2 乐谱和编曲。");
  const expected = draftSource(source);
  if (panel.first)
    expected.performance = initialPerformance(expected.bars.length);
  const edits = plan(panel, expected.performance.tracks, op);
  if (!edits.length) throw new Error("附加轨没有变化。");
  const text = await editDraft(source, expected, edits, edit);
  if (!performanceControls(text)) throw new Error("附加轨回执无效。");
  return text;
}

// Compare the same arrangement and absolute bar. Switching only this track
// to the opposite layer keeps every other track's ordinal and seed intact.
export function trackPreview(
  panel: TrackPanel,
  index: number,
  bar: number,
  mode: Mode,
) {
  const row = panel.tracks[index];
  if (!row || panel.silent) return;
  const selected = bar >= 0 && bar < panel.timeline.length ? bar : 0;
  const start =
    row.section === "all" || panel.timeline[selected] === row.section
      ? selected
      : panel.timeline.indexOf(row.section);
  return { bar: start, mode: row.layer === "both" ? mode : row.layer };
}

export function omitTrack(
  source: string,
  index: number,
  mode: Mode,
  edit: Edit,
) {
  const row = trackPanel(source)?.tracks[index];
  if (!row || (row.layer !== "both" && row.layer !== mode))
    throw new Error("所选编曲未使用该附加轨。");
  return editTrack(
    source,
    {
      index,
      update: { ...row, layer: mode === "explore" ? "tension" : "explore" },
    },
    edit,
  );
}
