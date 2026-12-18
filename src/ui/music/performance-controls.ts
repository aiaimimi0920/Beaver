import { z } from "zod";
import { editScalar } from "./studio-controls";

const id = z.string().regex(/^[A-Za-z0-9_]{1,24}$/);
const percent = z.int().min(0).max(100);
const parts = { pad: percent, bass: percent, pluck: percent };
export const backing = z.strictObject({
  explore: z.strictObject(parts),
  tension: z.strictObject({ ...parts, drums: percent }),
});
export type Backing = z.infer<typeof backing>;
export const bus = z.enum(["music", "ambience", "effects"]);
export type Bus = z.infer<typeof bus>;
export const busNames = { music: "配乐", ambience: "环境声", effects: "音效" };
const mixer = z.strictObject({
  music: percent,
  ambience: percent,
  effects: percent,
  duck: percent,
  recover: z.int().min(50).max(2000),
});
export type Mixer = z.infer<typeof mixer>;
const binding = z
  .strictObject({
    signal: id,
    state: z.enum(["explore", "tension"]).optional(),
    section: id.optional(),
    cue: id.optional(),
    range: z.tuple([percent, percent]).optional(),
    target: bus.optional(),
  })
  .refine((b) => !b.target || !!b.range)
  .refine((b) => !!(b.state || b.section || b.cue || b.range));
export type Binding = z.infer<typeof binding>;
const degree = z.int().min(0).max(2);
const commonCue = {
  event: id.refine((name) => name !== "pickup"),
  grid: z.enum(["now", "beat", "bar"]),
  level: z.int().min(1).max(100),
};
const gesture = z.strictObject({
  ...commonCue,
  voice: id,
  degrees: z.tuple([degree, degree, degree]),
  register: degree,
  gap: z.int().min(0).max(120),
});
export const surfaces = { wood: "木块", ceramic: "陶器", metal: "金属" };
const impact = z.strictObject({
  ...commonCue,
  impact: z.enum(Object.keys(surfaces) as (keyof typeof surfaces)[]),
  hz: z.int().min(80).max(2400),
  hardness: percent,
  position: z.int().min(1).max(99),
  decay: z.int().min(15).max(500),
  pan: z.int().min(-100).max(100),
});
export type Gesture = z.infer<typeof gesture>;
export type Impact = z.infer<typeof impact>;
export const cue = z.union([gesture, impact]);
export type Cue = z.infer<typeof cue>;
export const layers = {
  both: "两种状态",
  explore: "仅探索",
  tension: "仅紧张",
};
export const variations = {
  fixed: "固定",
  seeded: "种子变奏",
  stream: "持续生成",
};
export const track = z
  .strictObject({
    voice: id,
    section: id,
    layer: z.enum(["both", "explore", "tension"]),
    variation: z.enum(["fixed", "seeded", "stream"]),
    pulses: z.int().min(1).max(16),
    rotation: z.int().min(0).max(15),
    length: z.int().min(1).max(16),
    degrees: z.array(degree).min(1).max(16),
    register: degree,
    level: z.int().min(1).max(100),
  })
  .refine((t) => t.pulses * t.length <= 32);
export type Track = z.infer<typeof track>;
const performance = z.object({
  intensity: percent,
  backing: backing.optional(),
  mixer: mixer.optional(),
  bindings: z.array(binding).max(16).default([]),
  sections: z
    .array(z.object({ name: id, bars: z.int().min(1).max(32) }))
    .min(1)
    .max(16),
  tracks: z.array(track).max(6),
  cues: z.array(cue).max(8),
});

export const timing = { now: "即时", beat: "对拍", bar: "对小节" };

export function performanceControls(text: string) {
  if (text.length > 32768) return;
  try {
    const raw = JSON.parse(text);
    if (raw?.format !== "beaver.music/2" || !Array.isArray(raw.bars)) return;
    const parsed = performance.safeParse(raw.performance);
    if (!parsed.success) return;
    const data = parsed.data;
    const sections = new Set(["all", ...data.sections.map((s) => s.name)]);
    const cues = new Set(["pickup", ...data.cues.map((c) => c.event)]);
    if (
      sections.size !== data.sections.length + 1 ||
      data.tracks.some((t) => !sections.has(t.section)) ||
      cues.size !== data.cues.length + 1 ||
      new Set(data.bindings.map((b) => b.signal)).size !==
        data.bindings.length ||
      data.bindings.some(
        (b) =>
          (b.cue && !cues.has(b.cue)) ||
          (b.target && !data.mixer) ||
          (b.section && !data.sections.some((s) => s.name === b.section)),
      )
    )
      return;
    const timeline = data.sections.flatMap(({ name, bars }) =>
      Array<string>(bars).fill(name),
    );
    if (timeline.length === raw.bars.length) return { ...data, timeline };
  } catch {
    // Hide the form while an incomplete source is being typed. Native compilation is authoritative.
  }
}

// Keep the authored whitespace, melody and all bindings unchanged. An
// unconfigured score stays on its original playback clock until opted in.
export function editMixer(
  text: string,
  edit: "enable" | "disable" | { key: keyof Mixer; value: number },
) {
  const data = performanceControls(text);
  const keys = [...text.matchAll(/"performance"\s*:\s*\{/g)];
  const entries = [...text.matchAll(/"mixer"\s*:\s*\{[^{}]*\}/g)];
  if (!data || keys.length !== 1 || entries.length !== Number(!!data.mixer))
    throw new Error("混音位置不唯一，请核对乐谱。");
  const expected = JSON.parse(text);
  const program = expected.performance;
  let next: string;
  if (edit === "enable" && !data.mixer) {
    const at = keys[0]!.index + keys[0]![0].length;
    const initial: Mixer = {
      music: 100,
      ambience: 100,
      effects: 100,
      duck: 30,
      recover: 250,
    };
    expected.performance = { mixer: initial, ...program };
    next =
      text.slice(0, at) +
      '"mixer":' +
      JSON.stringify(initial) +
      "," +
      text.slice(at);
  } else if (edit === "disable" && data.mixer) {
    if (data.bindings.some((b) => b.target))
      throw new Error("请先移除游戏绑定中的分组音量映射。");
    const entry = entries[0]!;
    const before = text.slice(0, entry.index);
    const after = text.slice(entry.index + entry[0].length);
    next = /^\s*,/.test(after)
      ? before + after.replace(/^\s*,/, "")
      : before.replace(/,\s*$/, "") + after;
    delete program.mixer;
  } else if (typeof edit === "object" && data.mixer) {
    next = editScalar(
      text,
      expected,
      program.mixer,
      edit.key,
      edit.value,
      0,
      1,
    );
  } else {
    throw new Error("请核对分组混音的启用状态。");
  }
  if (new TextEncoder().encode(next).length > 32768)
    throw new Error("乐谱超过 32 KiB");
  if (
    !performanceControls(next) ||
    JSON.stringify(JSON.parse(next)) !== JSON.stringify(expected)
  )
    throw new Error("混音参数无效或与源码不符。");
  return next;
}

// Only touch the selected flat rule (including its optional numeric pair).
// Ambiguous or escaped field names require manual source editing.
export function editBinding(text: string, index: number, rule?: Binding) {
  const data = performanceControls(text);
  if (
    !data ||
    !Number.isInteger(index) ||
    index < 0 ||
    index > data.bindings.length
  )
    throw new Error("请先检查绑定位置");
  if (rule && !binding.safeParse(rule).success)
    throw new Error(
      "信号名限 1–24 个英文字母、数字或下划线，至少选择一项操作。",
    );
  const expected = JSON.parse(text);
  const program = expected.performance;
  const rows: Binding[] = program.bindings ?? [];
  const adding = index === rows.length;
  if (adding && (!rule || rows.length === 16))
    throw new Error("最多 16 个游戏绑定");
  const key = [...text.matchAll(/"performance"\s*:\s*\{/g)];
  const lists = [
    ...text.matchAll(/"bindings"\s*:\s*\[((?:[^\[\]]|\[[\s,\d]+\])*)\]/g),
  ];
  const ambiguous = new Error("绑定位置不唯一，请在源码中核对。");
  if (key.length !== 1 || lists.length !== Number(!!program.bindings))
    throw ambiguous;
  let next: string;
  if (!program.bindings) {
    const at = key[0]!.index + key[0]![0].length;
    expected.performance = { bindings: [rule], ...program };
    next =
      text.slice(0, at) +
      '"bindings":' +
      JSON.stringify([rule]) +
      "," +
      text.slice(at);
  } else {
    const list = lists[0]!;
    const inner = list[1]!;
    const offset = list.index + list[0].length - 1 - inner.length;
    const records = [...inner.matchAll(/\{[^{}]*\}/g)];
    if (
      records.length !== rows.length ||
      records.some(
        (m, i) =>
          [...m[0].matchAll(/"[^"]+"\s*:/g)].length !==
          Object.keys(rows[i]!).length,
      )
    )
      throw ambiguous;
    const begin = (n: number) => offset + records[n]!.index;
    const end = (n: number) => begin(n) + records[n]![0].length;
    let start = adding ? offset + inner.length : begin(index);
    let stop = adding ? start : end(index);
    if (rule) {
      rows[index] = rule;
    } else {
      if (index > 0) start = end(index - 1);
      else if (rows.length > 1) stop = begin(1);
      rows.splice(index, 1);
    }
    const replacement = rule
      ? (adding && index ? "," : "") + JSON.stringify(rule)
      : "";
    next = text.slice(0, start) + replacement + text.slice(stop);
  }
  if (JSON.stringify(JSON.parse(next)) !== JSON.stringify(expected))
    throw ambiguous;
  if (new TextEncoder().encode(next).length > 32768)
    throw new Error("乐谱超过 32 KiB");
  if (!performanceControls(next))
    throw new Error("请检查信号名是否重复、音效与乐段是否存在。");
  return next;
}

export type EditKey = "intensity" | "grid" | "layer" | "variation" | "rotation";

export function editPerformance(
  text: string,
  key: EditKey,
  value: string | number,
  index = 0,
) {
  if (!performanceControls(text) || !Number.isInteger(index))
    throw new Error("请先检查编曲与事件定义");
  const expected = JSON.parse(text);
  const rules = expected.performance;
  const group =
    key === "intensity" ? [rules] : key === "grid" ? rules.cues : rules.tracks;
  const next = editScalar(
    text,
    expected,
    group[index],
    key,
    value,
    index,
    group.length,
  );
  if (!performanceControls(next)) throw new Error("编曲参数无效");
  return next;
}
