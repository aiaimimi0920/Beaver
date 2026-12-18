import {
  cue,
  performanceControls,
  type Binding,
  type Cue,
} from "./performance-controls";
import {
  draftSource,
  editDraft,
  initialPerformance,
  type Edit,
} from "./draft-edit";
import { studioControls } from "./studio-controls";

export type CueChange =
  | { add: Cue; signal: string }
  | { update: Cue }
  | { remove: string; signals: string[] };

type Program = { cues: Cue[]; bindings?: Binding[] };

export function cuePanel(source: string) {
  const studio = studioControls(source)?.studio;
  if (!studio) return;
  const raw = JSON.parse(source);
  const data = performanceControls(source);
  if (
    !data &&
    ("performance" in raw ||
      !Array.isArray(raw.bars) ||
      !raw.bars.length ||
      raw.bars.length > 32)
  )
    return;
  return {
    voices: studio.instruments.map((v) => v.id),
    pickup: studio.pickup.instrument,
    cues: data?.cues ?? [],
    bindings: data?.bindings ?? [],
    first: !data,
  };
}

export function cueLinks(rules: Binding[], event: string) {
  const refs = rules.filter((b) => b.cue === event);
  return {
    names: refs.map((b) => b.signal),
    simple: refs.every((b) => !b.range && !b.state && !b.section),
  };
}

function plan(program: Program, voices: string[], change: CueChange) {
  const { cues, bindings = [] } = program;
  if ("remove" in change) {
    const i = cues.findIndex((c) => c.event === change.remove);
    if (i < 0) throw new Error("要移除的音效不存在。");
    const { names, simple } = cueLinks(bindings, change.remove);
    if (!simple || JSON.stringify(change.signals) !== JSON.stringify(names))
      throw new Error("请先核对并解除游戏绑定：" + names.join("、"));
    cues.splice(i, 1);
    if (names.length)
      program.bindings = bindings.filter((b) => !names.includes(b.signal));
    return [
      ...names.map((removeBinding) => ({ removeBinding })),
      { removeCue: change.remove },
    ];
  }
  const entry = "add" in change ? change.add : change.update;
  if (
    !cue.safeParse(entry).success ||
    ("voice" in entry && !voices.includes(entry.voice))
  )
    throw new Error(
      "请检查乐器和音效参数。名称限 1–24 个英文字母、数字或下划线，不能用 pickup。",
    );
  const i = cues.findIndex((c) => c.event === entry.event);
  if ("add" in change) {
    if (i >= 0) throw new Error("音效名已存在：" + entry.event);
    if (cues.length >= 8) throw new Error("最多 8 个命名音效。");
    cues.push(entry);
    const { signal } = change;
    if (!signal) return [{ addCue: entry }];
    if (!/^[A-Za-z0-9_]{1,24}$/.test(signal))
      throw new Error("信号名限 1–24 个英文字母、数字或下划线。");
    if (bindings.some((b) => b.signal === signal))
      throw new Error("游戏信号已存在：" + signal);
    if (bindings.length >= 16) throw new Error("最多 16 个游戏绑定。");
    const rule = { signal, cue: entry.event };
    program.bindings = [...bindings, rule];
    return [{ addCue: entry }, { addBinding: rule }];
  }
  const original = cues[i];
  if (!original) throw new Error("要修改的音效不存在。");
  cues[i] = entry;
  if ("impact" in entry !== "impact" in original)
    return [{ replaceCue: entry }];
  const fields =
    "impact" in entry
      ? [
          "impact",
          "grid",
          "hz",
          "hardness",
          "position",
          "decay",
          "pan",
          "level",
        ]
      : ["voice", "grid", "degrees", "register", "gap", "level"];
  const changes = (
    before: Record<string, unknown>,
    after: Record<string, unknown>,
  ) =>
    fields
      .filter(
        (key) => JSON.stringify(before[key]) !== JSON.stringify(after[key]),
      )
      .map((key) => ({
        target: "/performance/cues/" + i + "/" + key,
        value: after[key],
      }));
  return changes(original, entry);
}

export async function editCue(
  source: string,
  change: CueChange,
  edit: Edit,
  preview = false,
) {
  const panel = cuePanel(source);
  if (!panel) throw new Error("请先检查 v2 乐谱和互动规则。");
  const expected = draftSource(source);
  if (panel.first) {
    expected.performance = initialPerformance(expected.bars.length);
  }
  const edits = plan(expected.performance, panel.voices, change);
  if (preview && expected.performance.mixer?.effects === 0)
    throw new Error("音效组已静音，请先调高音效音量。");
  if (preview && !edits.length) return source;
  if (!edits.length) throw new Error("音效参数没有变化。");
  const text = await editDraft(source, expected, edits, edit);
  if (!performanceControls(text)) throw new Error("音效修改回执无效。");
  return text;
}
