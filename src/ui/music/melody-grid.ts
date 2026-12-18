import { z } from "zod";
import { scoreFields } from "./score-fields";

const note = z.tuple([
  z.int().min(0).max(15),
  z.int().min(0).max(14),
  z.int().min(1).max(16),
]);
export type Note = z.infer<typeof note>;
const measure = z.strictObject({
  root: z.int().min(0).max(6),
  drums: z.string().regex(/^[.ksh]{16}$/),
  melody: z
    .array(note)
    .max(16)
    .refine((notes) =>
      notes.every(
        ([at, , length], i) => at + length <= (notes[i + 1]?.[0] ?? 16),
      ),
    ),
});
const score = z.object({
  format: z.enum(["beaver.music/1", "beaver.music/2"]),
  tonic: z.int().min(48).max(59),
  scale: z.enum(["major", "minor", "dorian"]),
  bpm: z.int().min(60).max(180),
  bars: z.array(measure).min(1).max(32),
});
export type Melody = z.infer<typeof score>;
export type Edit =
  { root: number } | { add: Note } | { index: number; replace: Note | null };

// These fields are the visual editor's projection, not a second compiler.
// The native compiler still checks the entire draft before playback and save.
export function readMelody(source: string): Melody | undefined {
  if (source.length > 32768 || new TextEncoder().encode(source).length > 32768)
    return;
  try {
    const result = score.safeParse(JSON.parse(source));
    if (result.success) return result.data;
  } catch {
    // The source editor may currently contain an unfinished JSON document.
  }
}

function patchNotes(
  raw: string,
  notes: Note[],
  edit: Exclude<Edit, { root: number }>,
) {
  const spans = [...raw.matchAll(/\[\s*\d+[\d,\s]*\]/g)];
  const start = (i: number) => spans[i]!.index;
  const end = (i: number) => start(i) + spans[i]![0].length;
  if ("add" in edit) {
    const next = notes.findIndex(([at]) => at > edit.add[0]);
    const value = JSON.stringify(edit.add);
    if (next >= 0) {
      notes.splice(next, 0, edit.add);
      return raw.slice(0, start(next)) + value + ", " + raw.slice(start(next));
    }
    const pos = notes.length ? end(notes.length - 1) : 1;
    notes.push(edit.add);
    return (
      raw.slice(0, pos) + (spans.length ? ", " : "") + value + raw.slice(pos)
    );
  }
  const { index, replace } = edit;
  if (!Number.isInteger(index) || !spans[index])
    throw new Error("请选择已有音符");
  if (replace === null) {
    notes.splice(index, 1);
    if (spans[index + 1])
      return raw.slice(0, start(index)) + raw.slice(start(index + 1));
    return (
      raw.slice(0, index ? end(index - 1) : start(index)) +
      raw.slice(end(index))
    );
  }
  notes[index] = replace;
  let column = 0;
  const changed = spans[index]![0].replace(/\d+/g, () =>
    String(replace[column++]),
  );
  return raw.slice(0, start(index)) + changed + raw.slice(end(index));
}

export function editMelody(source: string, bar: number, edit: Edit) {
  const view = readMelody(source);
  if (!view || !Number.isInteger(bar) || !view.bars[bar])
    throw new Error("请先检查旋律和小节位置");
  const field = "root" in edit ? "root" : "melody";
  const starts = scoreFields(source)
    .filter(({ key }) => key === field)
    .map(({ value }) => value);
  if (starts.length !== view.bars.length) throw new Error("小节字段位置不唯一");
  const offset = starts[bar]!;
  const expected = JSON.parse(source);
  const row: Melody["bars"][number] = expected.bars[bar];
  const rest = source.slice(offset);
  let next: string;
  if ("root" in edit) {
    if (!/^[0-6]\s*[,}]/.test(rest)) throw new Error("请检查和弦根音");
    row.root = edit.root;
    next = source.slice(0, offset) + edit.root + rest.slice(1);
  } else {
    const raw = /^\[\s*(?:\[[\d,\s]*\][,\s]*)*\]/.exec(rest)?.[0];
    if (!raw || JSON.stringify(JSON.parse(raw)) !== JSON.stringify(row.melody))
      throw new Error("无法定位旋律，请检查音符是否均为整数");
    const changed = patchNotes(raw, row.melody, edit);
    next = source.slice(0, offset) + changed + rest.slice(raw.length);
  }
  if (!measure.safeParse(row).success)
    throw new Error("音符不能重叠、越过相邻音符或超出本小节和音域");
  if (new TextEncoder().encode(next).length > 32768)
    throw new Error("编辑后乐谱超过 32 KiB");
  if (JSON.stringify(expected) !== JSON.stringify(JSON.parse(next)))
    throw new Error("旋律与源码位置不符，未应用修改");
  return next;
}
