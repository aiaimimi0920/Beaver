import type { DocumentEditorState } from "../document-read-intent";
import { ordered } from "./draft-edit";
import type { Action } from "./live-session";
import { takeText, validateTake } from "./take-import";

type Bridge = Pick<
  NonNullable<Window["beaver"]["music"]>,
  "rescore" | "session"
>;

// Changing a patch can change the voice compatibility ID in either direction.
// Check each receipt against its own source, never just accept an arbitrary ID.
export function voiceVersion(score: {
  performance?: { backing?: unknown; cues?: object[] };
  studio?: { instruments: { model: string }[] };
}) {
  if (score.performance?.cues?.some((c) => "impact" in c))
    return "beaver.voices/4";
  if (score.performance?.backing) return "beaver.voices/3";
  return score.studio?.instruments.some((p) => p.model === "bowed")
    ? "beaver.voices/2"
    : "beaver.voices/1";
}

export function clockVersion(
  score: { performance?: { mixer?: unknown; bindings?: unknown[] } },
  events: [number, Action][],
) {
  if (events.some(([, action]) => "strike" in action)) return "beaver.clock/4";
  if (score.performance?.mixer) return "beaver.clock/3";
  return score.performance?.bindings?.length
    ? "beaver.clock/2"
    : "beaver.clock/1";
}

// Use the exact open editor buffers, not another disk read that can silently
// lose a draft or differ from the recording that was just inspected.
export function openedTakes({
  documents,
  drafts,
}: Pick<DocumentEditorState, "documents" | "drafts">) {
  return Object.fromEntries(
    Object.entries(documents)
      .filter(([path]) => path.endsWith(".btake"))
      .map(([path, doc]) => [path, drafts[path] ?? doc.text]),
  );
}

export async function compareTake(
  input: File | string,
  source: string,
  bridge: Bridge,
) {
  if (
    !source ||
    source.length > 32768 ||
    new TextEncoder().encode(source).length > 32768 ||
    /[\uD800-\uDFFF]/u.test(source) ||
    source.charCodeAt(0) === 0xfeff
  )
    throw new Error("候选乐谱应为 UTF-8 无 BOM 文本，最多 32 KiB");
  const original = await takeText(input);
  const packet = await bridge.rescore(original, source);
  if (
    !(packet instanceof ArrayBuffer) ||
    !packet.byteLength ||
    packet.byteLength > 262144
  )
    throw new Error("对照重放回执无效");
  const derived = new TextDecoder("utf-8", {
    fatal: true,
    ignoreBOM: true,
  }).decode(packet);
  const a = JSON.parse(original);
  const b = JSON.parse(derived);
  const before = JSON.parse(a.source);
  const after = JSON.parse(source);
  if (
    b?.source !== source ||
    a?.format !== "beaver.take/1" ||
    b.format !== a.format ||
    b.frames !== a.frames ||
    b.rate !== a.rate ||
    a.models !== voiceVersion(before) ||
    b.models !== voiceVersion(after) ||
    !Array.isArray(a.events) ||
    ordered(b.events) !== ordered(a.events) ||
    a.engine !== clockVersion(before, a.events) ||
    b.engine !== clockVersion(after, b.events)
  )
    throw new Error("对照重放的乐谱、时长或输入与请求不符");
  // Reopen the returned bytes through the real replay path before enabling
  // playback or creation of a new document. This also verifies hash and seed.
  const { seconds, events } = await validateTake(derived, bridge.session);
  return {
    original,
    derived,
    seconds,
    events,
    identical: a.source === source,
    oldBpm: before.bpm as number,
    newBpm: after.bpm as number,
  };
}
