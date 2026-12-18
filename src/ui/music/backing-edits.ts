import {
  draftSource,
  editDraft,
  initialPerformance,
  type Edit,
} from "./draft-edit";
import {
  backing,
  performanceControls,
  type Backing,
} from "./performance-controls";
import { studioControls } from "./studio-controls";

export const fullBacking: Backing = {
  explore: { pad: 100, bass: 100, pluck: 100 },
  tension: { pad: 100, bass: 100, pluck: 100, drums: 100 },
};

export function backingPanel(source: string) {
  if (!studioControls(source)) return;
  const raw = JSON.parse(source);
  const data = performanceControls(source);
  if (
    !Array.isArray(raw.bars) ||
    !raw.bars.length ||
    raw.bars.length > 32 ||
    (!data && "performance" in raw)
  )
    return;
  return {
    first: !data,
    levels: data?.backing,
    silent: data?.mixer?.music === 0,
  };
}

export async function editBacking(
  source: string,
  next: Backing | undefined,
  edit: Edit,
) {
  const panel = backingPanel(source);
  if (!panel) throw new Error("请先检查 v2 乐谱和编曲。");
  const expected = draftSource(source);
  const before = panel.levels;
  if (panel.first)
    expected.performance = initialPerformance(expected.bars.length);
  const program = expected.performance;
  if (next === undefined) {
    if (!before) throw new Error("已在使用默认伴奏。");
    delete program.backing;
    return editDraft(source, expected, [{ removeBacking: true }], edit);
  }
  const parsed = backing.safeParse(next);
  if (!parsed.success) throw new Error("基础伴奏各声部音量应为 0–100 的整数。");
  program.backing = parsed.data;
  if (!before)
    return editDraft(source, expected, [{ addBacking: parsed.data }], edit);
  const edits = [];
  for (const mode of ["explore", "tension"] as const) {
    const previous: Record<string, number> = before[mode];
    for (const [name, value] of Object.entries(parsed.data[mode])) {
      if (value !== previous[name])
        edits.push({
          target: "/performance/backing/" + mode + "/" + name,
          value,
        });
    }
  }
  if (!edits.length) throw new Error("基础伴奏没有变化。");
  return editDraft(source, expected, edits, edit);
}
