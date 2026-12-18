import { decodeEdit, draftSource, type Edit } from "./draft-edit";
import { performanceControls } from "./performance-controls";
import { scoreGrid } from "./score-grid";
import type { DrumChange, readComparison } from "./task-comparison";

export type ScorePair = Awaited<ReturnType<typeof readComparison>>;

// A bar has a position but no persistent ID. Never guess a correspondence
// across section changes or try to match the user's edited notes by value.
function layout(source: string) {
  const grid = scoreGrid(source);
  if (!grid) throw new Error("请先检查乐谱，每小节的鼓点应直接写成 16 格。");
  const score = draftSource(source);
  const timeline =
    "performance" in score
      ? performanceControls(source)?.timeline
      : Array<string>(grid.bars.length).fill("main");
  if (!timeline) throw new Error("请先检查乐谱的乐段与演奏规则。");
  return {
    bars: grid.bars,
    timeline,
    shape: JSON.stringify([score.format, timeline]),
  };
}

export function drumOptions(pair: ScorePair, source: string) {
  if (!pair.drums?.cells) throw new Error("没有可逐格采纳的鼓点改动。");
  const current = layout(source);
  if (
    layout(pair.original).shape !== current.shape ||
    layout(pair.edited).shape !== current.shape
  )
    throw new Error("乐谱版本、小节数或乐段布局不同，不能按位置采纳。");
  const rows = pair.drums.bars.map(({ bar, steps }) => {
    const { pattern, offset } = current.bars[bar]!;
    const cells = steps.map((step) => {
      const hit = pattern[step.index]!;
      return {
        ...step,
        hit,
        key: bar * 16 + step.index,
        available: hit === step.before,
        conflict: hit !== step.before && hit !== step.after,
      };
    });
    return { bar, section: current.timeline[bar]!, pattern, offset, cells };
  });
  const cells = rows.flatMap((row) => row.cells);
  return {
    source,
    rows,
    conflicts: cells.filter((cell) => cell.conflict).length,
    available: cells.filter((cell) => cell.available).map((cell) => cell.key),
  };
}

export async function previewDrums(
  options: ReturnType<typeof drumOptions>,
  selected: ReadonlySet<number>,
  edit: Edit,
) {
  if (
    !selected.size ||
    [...selected].some((key) => !options.available.includes(key))
  )
    throw new Error("请选择未冲突且尚未采纳的鼓格。");
  const edits = [];
  const drumBars: DrumChange[] = [];
  let expected = options.source;
  for (const { bar, pattern, cells, offset } of options.rows) {
    const steps = cells.filter((cell) => selected.has(cell.key));
    if (!steps.length) continue;
    const hits = [...pattern];
    for (const { index, after } of steps) hits[index] = after;
    const value = hits.join("");
    edits.push({ target: "/bars/" + bar + "/drums", value });
    drumBars.push({ bar, steps });
    expected = expected.slice(0, offset) + value + expected.slice(offset + 16);
  }
  // The native compiler validates both sources. A semantically equivalent
  // rewrite (including different whitespace) is not an acceptable receipt.
  const text = decodeEdit(await edit(options.source, edits));
  if (text !== expected) throw new Error("修改回执与选中的鼓格不符，未应用。");
  return { text, drumBars };
}
