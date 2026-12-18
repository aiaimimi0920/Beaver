import { z } from "zod";
import { scoreFields } from "./score-fields";

const model = z.enum(["string", "bell", "fm", "bowed"]);
const vibrato = z.int().min(0).max(40);
const instrument = z
  .strictObject({
    id: z.string().regex(/^[A-Za-z0-9_]{1,24}$/),
    model,
    vibrato: vibrato.optional(),
    attack: z.int(),
    release: z.int(),
    decay: z.int(),
    position: z.int(),
    brightness: z.int(),
    material: z.int(),
    pan: z.int(),
    gain: z.int(),
  })
  .refine((p) => p.model === "bowed" || p.vibrato === undefined);
const studioScore = z.object({
  format: z.literal("beaver.music/2"),
  lead: z.string(),
  studio: z.object({
    instruments: z.array(instrument).min(1).max(12),
    pickup: z.object({
      instrument: z.string(),
      spacing: z.int(),
      octave: z.int(),
    }),
    room: z.object({ size: z.int(), mix: z.int(), damping: z.int() }),
    wind: z.int(),
    rain: z.int(),
    seed: z.int(),
  }),
});

export function studioControls(text: string) {
  if (text.length > 32768) return;
  try {
    const parsed = studioScore.safeParse(JSON.parse(text));
    if (parsed.success) return parsed.data;
  } catch {
    // Let the compiler diagnose a draft while the user is still typing.
  }
}

type Instrument = z.infer<typeof instrument>;
export type Control =
  | "lead"
  | "wind"
  | "rain"
  | "seed"
  | "spacing"
  | "octave"
  | "instrument"
  | "size"
  | "mix"
  | "damping"
  | Exclude<keyof Instrument, "id">;

// The optional bow-only property need not occur on every instrument. Locate
// the selected model's own flat object, not the Nth vibrato in the document.
function editVibrato(
  text: string,
  expected: { studio: { instruments: Instrument[] } },
  index: number,
  depth: number | undefined,
) {
  const fields = scoreFields(text);
  const models = fields.filter((f) => f.key === "model");
  const patch = expected.studio.instruments[index]!;
  if (
    models.length !== expected.studio.instruments.length ||
    patch.model !== "bowed"
  )
    throw new Error("请先选择弓弦乐器");
  const owner = models[index]!.owner;
  const match = fields.find((f) => f.owner === owner && f.key === "vibrato");
  let next: string;
  if (!match) {
    // The instrument schema contains only integers and identifier strings.
    const at = text.indexOf("}", owner);
    const before = text.slice(0, at).trimEnd();
    next = before + ', "vibrato": ' + depth + text.slice(before.length);
  } else {
    const raw = /^-?\d+(?=\s*[,}])/.exec(text.slice(match.value))?.[0];
    if (!raw) throw new Error("请检查揉弦音分");
    const after = text.slice(match.value + raw.length);
    if (depth !== undefined) {
      next = text.slice(0, match.value) + depth + after;
    } else {
      const before = text.slice(0, match.start);
      next = /,\s*$/.test(before)
        ? before.replace(/,\s*$/, "") + after
        : before + after.replace(/^\s*,\s*/, "");
    }
  }
  if (depth === undefined) delete patch.vibrato;
  else patch.vibrato = depth;
  if (JSON.stringify(expected) !== JSON.stringify(JSON.parse(next)))
    throw new Error("揉弦参数与源码不符，请重新读取");
  if (new TextEncoder().encode(next).length > 32768)
    throw new Error("编辑后乐谱超过 32 KiB");
  return next;
}

// Keep unrelated fields byte-for-byte, including the other instruments.
export function editStudio(
  text: string,
  key: Control,
  value: string | number,
  index = 0,
) {
  const score = studioControls(text);
  if (!score || !Number.isInteger(index) || !score.studio.instruments[index])
    throw new Error("请先检查乐器定义");
  const expected = JSON.parse(text);
  const studio = expected.studio;
  if (key === "vibrato") {
    if (!vibrato.safeParse(value).success || typeof value !== "number")
      throw new Error("揉弦深度应为 0–40 音分");
    return editVibrato(text, expected, index, value);
  }
  if (key === "model") {
    if (!model.safeParse(value).success) throw new Error("不支持的乐器模型");
    if (value !== "bowed" && studio.instruments[index].vibrato !== undefined)
      text = editVibrato(text, expected, index, undefined);
  }
  const voice = Object.hasOwn(score.studio.instruments[index]!, key);
  const target = voice
    ? studio.instruments[index]
    : key === "lead"
      ? expected
      : Object.hasOwn(score.studio.room, key)
        ? studio.room
        : Object.hasOwn(score.studio.pickup, key)
          ? studio.pickup
          : studio;
  return editScalar(
    text,
    expected,
    target,
    key,
    value,
    voice ? index : 0,
    voice ? studio.instruments.length : 1,
    voice ? "model" : undefined,
  );
}

export function editScalar(
  text: string,
  expected: unknown,
  target: Record<string, unknown>,
  key: string,
  value: string | number,
  index: number,
  count: number,
  ownerKey?: string,
) {
  if (
    !target ||
    !Object.hasOwn(target, key) ||
    typeof value !== typeof target[key] ||
    (typeof value === "number" && !Number.isSafeInteger(value))
  )
    throw new Error("乐谱参数无效");
  // An impact has its own position, decay and pan. Only count fields on
  // instrument objects when editing the studio, regardless of table order.
  const fields = scoreFields(text);
  const owners = ownerKey
    ? new Set(fields.filter((f) => f.key === ownerKey).map((f) => f.owner))
    : undefined;
  const tokens = fields.filter(
    (f) => f.key === key && (!owners || owners.has(f.owner)),
  );
  const match = tokens[index];
  if (!match || tokens.length !== count)
    throw new Error("参数位置不唯一，请在源码中核对 " + key);
  const start = match.value;
  const original = /^(?:"[A-Za-z0-9_]+"|-?\d+)(?=\s*[,}])/.exec(
    text.slice(start),
  )?.[0];
  if (!original) throw new Error("请在源码中核对 " + key);
  const next =
    text.slice(0, start) +
    JSON.stringify(value) +
    text.slice(start + original.length);
  target[key] = value;
  if (JSON.stringify(expected) !== JSON.stringify(JSON.parse(next)))
    throw new Error("参数与源码不符，请重新读取");
  return next;
}
