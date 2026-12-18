import { z } from "zod";
import { bus, type Binding, type Mixer } from "./performance-controls";

const amplitude = z.number().nonnegative();
const frame = z.int().nonnegative();
const eventName = z.string().regex(/^[A-Za-z0-9_]{1,24}$/);
const percent = z.int().min(0).max(100);
const mix = z
  .object({
    music: amplitude,
    ambience: amplitude,
    effects: amplitude,
    maxDuck: amplitude.max(1),
    currentDuck: amplitude.max(1),
  })
  .refine((m) => m.currentDuck <= m.maxDuck)
  .nullish();
const bound = z.object({
  signal: eventName,
  state: z.enum(["explore", "tension"]).nullable(),
  section: eventName.nullable(),
  scoreBar: frame.max(31),
  cue: eventName.nullable(),
  requestFrame: frame,
  attackFrame: frame.nullable(),
  boundaryFrame: frame,
  intensity: z.tuple([percent, percent]).nullable(),
  target: bus.nullish(),
  deltaPeak: z.tuple([amplitude, amplitude]),
});
const cue = z.object({
  event: eventName,
  grid: z.enum(["now", "beat", "bar"]),
  requestFrame: frame,
  attackFrame: frame,
  responseFrame: frame.nullable(),
  deltaRms: amplitude,
  backingRms: amplitude,
  deltaPeak: amplitude,
  effectsPeak: amplitude.nullish(),
  effectsRms: amplitude.nullish(),
  effectsResponseFrame: frame.nullish(),
});
const warnings = z.array(z.string().max(512)).max(256);
const signal = z.object({
  peak: amplitude,
  rms: amplitude,
  dc: z.number(),
  clipped: z.int().nonnegative(),
  bandRms: z.tuple([amplitude, amplitude, amplitude]),
});
const pass = z.object({
  frames: z.int().positive(),
  left: signal,
  right: signal,
  lufs: z.number().nullable(),
  boundaryBar: z.int().positive(),
  boundaryDelta: amplitude,
  loopDelta: amplitude.nullable(),
  quietMs: z.int().nonnegative(),
});
const report = z.object({
  rate: z.literal(48000),
  bars: z.int().min(1).max(32),
  bpm: z.int().min(60).max(180),
  explore: pass,
  tension: pass,
  live: pass,
  cues: z.array(cue).min(1).max(9),
  bindings: z.array(bound).max(16),
  mix,
  warnings,
});
export type Report = z.infer<typeof report>;

const recorded = z.object({
  rate: z.literal(48000),
  revision: z.string().regex(/^[a-f0-9]{64}$/),
  bars: z.int().min(1).max(450),
  beats: z.int().min(1).max(1800),
  changes: frame,
  events: frame.max(2048),
  unplayed: z.array(eventName).max(8),
  replay: pass,
  mix,
  warnings,
});
export type TakeReport = z.infer<typeof recorded>;

export function readTakeQuality(raw: unknown, source: string): TakeReport {
  const parsed = recorded.safeParse(raw);
  if (parsed.success) {
    const data = parsed.data;
    const take = JSON.parse(source);
    const score = JSON.parse(take.source);
    const bpm = score.bpm;
    const bindings: Binding[] = score.performance?.bindings ?? [];
    const p = data.replay;
    if (
      take.format === "beaver.take/1" &&
      take.revision === data.revision &&
      take.rate === data.rate &&
      take.events?.length === data.events &&
      take.frames === p.frames &&
      validMix(data.mix, score.performance?.mixer, true) &&
      data.beats === Math.ceil((p.frames * bpm) / (60 * data.rate)) &&
      data.bars === Math.ceil(data.beats / 4) &&
      data.changes < data.bars &&
      data.unplayed.length <= data.events &&
      data.unplayed.every((name) =>
        take.events.some((row: unknown[]) => {
          const action = row[1] as {
            trigger?: string;
            strike?: { event: string };
            binding?: { signal: string };
          };
          return (
            (action?.trigger ??
              action?.strike?.event ??
              bindings.find((b) => b.signal === action?.binding?.signal)
                ?.cue) === name
          );
        }),
      ) &&
      p.loopDelta === null &&
      p.boundaryBar <= data.bars &&
      p.quietMs <= Math.floor((p.frames * 1000) / data.rate)
    )
      return data;
  }
  throw new Error("质检报告与当前演奏记录不符，请重新检查。");
}

function validBindings(
  data: Report,
  rules: Binding[],
  sections: { name: string; bars: number }[],
) {
  const bar = Math.floor((data.rate * 240) / data.bpm);
  const request = bar - data.rate / 10;
  return (
    rules.length === data.bindings.length &&
    data.bindings.every((row, i) => {
      const rule = rules[i]!;
      const cue = data.cues.find((c) => c.event === rule.cue);
      const sectionIndex = sections.findIndex((s) => s.name === rule.section);
      const expected = rule.section
        ? sections.slice(0, sectionIndex).reduce((sum, s) => sum + s.bars, 0)
        : 1 % data.bars;
      return (
        row.signal === rule.signal &&
        row.state === (rule.state ?? null) &&
        row.section === (rule.section ?? null) &&
        (!rule.section || sectionIndex >= 0) &&
        row.scoreBar === expected &&
        row.cue === (rule.cue ?? null) &&
        (row.target ?? undefined) === rule.target &&
        (!rule.cue || !!cue) &&
        row.boundaryFrame === bar &&
        row.requestFrame === request &&
        row.attackFrame ===
          (!cue ? null : cue.grid === "now" ? request : bar) &&
        JSON.stringify(row.intensity) === JSON.stringify(rule.range ?? null)
      );
    })
  );
}

function validMix(
  levels: Report["mix"],
  spec: Mixer | undefined,
  replay: boolean,
) {
  if (!spec || !levels) return !spec && !levels;
  const maximum = (spec.duck / 100) * (replay ? 1 : spec.effects / 100);
  return (
    levels.maxDuck <= maximum + 1e-6 &&
    (replay || bus.options.every((key) => spec[key] > 0 || levels[key] === 0))
  );
}

function validCues(
  data: Report,
  definitions: { event: string; grid: string }[],
) {
  const expected = [{ event: "pickup", grid: "now" }, ...definitions];
  const bar = Math.floor((data.rate * 240) / data.bpm);
  const request = Math.floor((bar * 5) / 8);
  const starts = {
    now: request,
    beat: Math.floor((data.rate * 180) / data.bpm),
    bar,
  };
  return (
    expected.length === data.cues.length &&
    data.cues.every(
      (c, i) =>
        c.event === expected[i]?.event &&
        c.grid === expected[i]?.grid &&
        c.requestFrame === request &&
        c.attackFrame === starts[c.grid] &&
        (data.mix
          ? c.effectsPeak != null &&
            c.effectsRms != null &&
            c.effectsRms <= c.effectsPeak + 1e-6 &&
            (c.effectsResponseFrame === null
              ? c.effectsPeak <= 0.0001
              : c.effectsResponseFrame !== undefined &&
                c.effectsPeak >= 0.0001 &&
                c.effectsResponseFrame >= c.attackFrame &&
                c.effectsResponseFrame < c.attackFrame + 28800)
          : c.effectsPeak == null &&
            c.effectsRms == null &&
            c.effectsResponseFrame == null) &&
        (c.responseFrame === null
          ? c.deltaPeak < 0.0001
          : c.deltaPeak >= 0.0001 &&
            c.responseFrame >= c.attackFrame &&
            c.responseFrame < c.attackFrame + 28800),
    )
  );
}

export function readQuality(raw: unknown, source: string): Report {
  const parsed = report.safeParse(raw);
  if (parsed.success) {
    const data = parsed.data;
    const score = JSON.parse(source);
    const valid = (p: Report["explore"], bars: number, live: boolean) =>
      p.frames === Math.floor((bars * 240 * data.rate) / data.bpm) &&
      p.boundaryBar <= bars &&
      (p.loopDelta === null) === live &&
      p.quietMs <= Math.floor((p.frames * 1000) / data.rate);
    if (
      score?.bpm === data.bpm &&
      score.bars?.length === data.bars &&
      valid(data.explore, data.bars, false) &&
      valid(data.tension, data.bars, false) &&
      validMix(data.mix, score.performance?.mixer, false) &&
      validCues(data, score.performance?.cues ?? []) &&
      validBindings(
        data,
        score.performance?.bindings ?? [],
        score.performance?.sections ?? [],
      ) &&
      valid(data.live, 3, true)
    )
      return data;
  }
  throw new Error("质检报告与当前乐谱不符，请重新检查。");
}

export function db(value: number) {
  return value === 0 ? "−∞" : (20 * Math.log10(value)).toFixed(1);
}
