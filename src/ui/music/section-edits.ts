import {
  draftSource,
  editDraft,
  initialPerformance,
  type Edit,
} from "./draft-edit";
import { performanceControls } from "./performance-controls";
import { studioControls } from "./studio-controls";

type Section = { name: string; bars: number };
export type SectionChange =
  | { kind: "renameSection"; from: string; to: string }
  | { kind: "splitSection"; name: string; firstBars: number; newName: string }
  | { kind: "mergeSections"; left: string; right: string }
  | { kind: "resizeSections"; left: string; right: string; firstBars: number };

function ranges(rows: Section[]) {
  let start = 1;
  return rows.map((row) => {
    const first = start;
    start += row.bars;
    return { ...row, first, last: start - 1 };
  });
}
export type Span = ReturnType<typeof ranges>[number];
export const describeSpan = (s: Span) =>
  s.name +
  " · 第 " +
  s.first +
  (s.first === s.last ? "" : "–" + s.last) +
  " 小节";

export function sectionPanel(source: string) {
  if (!studioControls(source)) return;
  const raw = JSON.parse(source);
  const program = performanceControls(source);
  if (
    !Array.isArray(raw.bars) ||
    !raw.bars.length ||
    raw.bars.length > 32 ||
    (!program && "performance" in raw)
  )
    return;
  return {
    first: !program,
    sections: ranges((program ?? initialPerformance(raw.bars.length)).sections),
    tracks: program?.tracks ?? [],
    bindings: program?.bindings ?? [],
  };
}
export type SectionPanel = NonNullable<ReturnType<typeof sectionPanel>>;

export function sectionPlan(panel: SectionPanel, change: SectionChange) {
  const { sections, tracks, bindings } = panel;
  const rows = sections.map(({ name, bars }) => ({ name, bars }));
  const name =
    "from" in change
      ? change.from
      : "name" in change
        ? change.name
        : change.left;
  const i = rows.findIndex((row) => row.name === name);
  const left = rows[i],
    right = rows[i + 1];
  if (!left) throw new Error("找不到指定乐段。");
  const title =
    "to" in change
      ? change.to
      : "newName" in change
        ? change.newName
        : undefined;
  if (title !== undefined) {
    if (!/^[A-Za-z0-9_]{1,24}$/.test(title) || title === "all")
      throw new Error("新段名用 1–24 个英文字母、数字或下划线，不能为 all。");
    if (rows.some((row) => row.name === title))
      throw new Error("新段名不能与已有段名相同。");
  }
  if ("right" in change && (!right || right.name !== change.right))
    throw new Error("请选择左侧乐段和紧邻的下一段。");
  function checkBoundary(n: number, total: number) {
    if (!Number.isInteger(n) || n < 1 || n >= total)
      throw new Error("分界两侧都要保留至少一个小节。");
  }
  let redirect: { from: string; to: string } | undefined;
  switch (change.kind) {
    case "renameSection":
      redirect = { from: left.name, to: change.to };
      left.name = change.to;
      break;
    case "splitSection":
      if (rows.length >= 16) throw new Error("最多 16 个乐段。");
      checkBoundary(change.firstBars, left.bars);
      rows.splice(i + 1, 0, {
        name: change.newName,
        bars: left.bars - change.firstBars,
      });
      left.bars = change.firstBars;
      break;
    case "mergeSections":
      redirect = { from: right!.name, to: left.name };
      left.bars += right!.bars;
      rows.splice(i + 1, 1);
      break;
    case "resizeSections": {
      const total = left.bars + right!.bars;
      checkBoundary(change.firstBars, total);
      if (change.firstBars === left.bars) throw new Error("分界没有变化。");
      left.bars = change.firstBars;
      right!.bars = total - change.firstBars;
      break;
    }
  }
  const layout = ranges(rows);
  const references: string[] = [];
  let needsConsent = false;
  function inspect(id: string, prefix: string, jump: boolean) {
    const a = sections.find((s) => s.name === id)!;
    const b = layout.find(
      (s) => s.name === (id === redirect?.from ? redirect.to : id),
    )!;
    const format = jump
      ? (s: Span) => s.name + " · 第 " + s.first + " 小节"
      : describeSpan;
    if (a.first !== b.first || (!jump && a.last !== b.last))
      needsConsent = true;
    if (format(a) !== format(b))
      references.push(prefix + "：" + format(a) + " → " + format(b));
  }
  tracks.forEach((t, index) => {
    if (t.section !== "all")
      inspect(t.section, "第 " + (index + 1) + " 轨", false);
  });
  for (const b of bindings)
    if (b.section) inspect(b.section, b.signal + " 跳转", true);
  return { rows, layout, redirect, references, needsConsent };
}

export async function editSection(
  source: string,
  change: SectionChange,
  confirmed: boolean,
  edit: Edit,
) {
  const panel = sectionPanel(source);
  if (!panel) throw new Error("请先检查 v2 乐谱和编曲。");
  const expected = draftSource(source);
  const { rows, redirect, needsConsent } = sectionPlan(panel, change);
  if (needsConsent && confirmed !== true)
    throw new Error("请先确认轨道范围或跳段位置的变化。");
  if (panel.first)
    expected.performance = initialPerformance(expected.bars.length);
  const program = expected.performance;
  program.sections = rows;
  if (redirect) {
    for (const row of [...program.tracks, ...(program.bindings ?? [])]) {
      if (row.section === redirect.from) row.section = redirect.to;
    }
  }
  const { kind, ...fields } = change;
  const payload = needsConsent ? { ...fields, allowChange: true } : fields;
  return editDraft(source, expected, [{ [kind]: payload }], edit);
}
