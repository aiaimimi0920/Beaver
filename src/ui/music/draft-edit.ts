import { scoreFields } from "./score-fields";

export type Edit = NonNullable<Window["beaver"]["music"]>["edit"];

// Mirrors the native initialization for the first track, cue or binding.
export function initialPerformance(bars: number) {
  return {
    intensity: 100,
    sections: [{ name: "main", bars }],
    tracks: [],
    cues: [],
  };
}

// Compare JSON without assuming the native serializer's field order.
// Never use this normalization to replace the user's actual source text.
export function ordered(value: unknown) {
  return JSON.stringify(value, (_, v) =>
    v && typeof v === "object" && !Array.isArray(v)
      ? Object.fromEntries(
          Object.keys(v)
            .sort()
            .map((k) => [k, v[k]]),
        )
      : v,
  );
}

export function draftSource(source: string) {
  if (
    source.length > 32768 ||
    new TextEncoder().encode(source).length > 32768 ||
    /[\uD800-\uDFFF]/u.test(source)
  )
    throw new Error("请先检查乐谱的长度和编码。");
  const expected = JSON.parse(source);
  scoreFields(source);
  return expected;
}

export function decodeEdit(packet: unknown) {
  if (
    !(packet instanceof ArrayBuffer) ||
    !packet.byteLength ||
    packet.byteLength > 32768
  )
    throw new Error("乐谱修改回执无效。");
  return new TextDecoder("utf-8", {
    fatal: true,
    ignoreBOM: true,
  }).decode(packet);
}

export async function editDraft(
  source: string,
  expected: unknown,
  edits: unknown[],
  edit: Edit,
) {
  const text = decodeEdit(await edit(source, edits));
  if (ordered(draftSource(text)) !== ordered(expected))
    throw new Error("乐谱修改与请求不符，未应用。");
  return text;
}
