import { openSession, type StreamBridge } from "./live-session";
import type { DocumentEditorState } from "../document-read-intent";

export type DraftKind = "btake" | "bmus" | "rescore" | "review";

export function addMusicDraft(
  state: DocumentEditorState,
  text: string,
  kind: DraftKind,
  id: string,
): DocumentEditorState {
  const path =
    kind === "rescore" || kind === "review"
      ? "music/" + kind + "-" + id + ".btake"
      : "music/take-" + id + "." + kind;
  return {
    ...state,
    selected: path,
    read: null,
    documents: {
      ...state.documents,
      [path]: { path, revision: null, text: "" },
    },
    drafts: { ...state.drafts, [path]: text },
  };
}

const limit = 256 * 1024;
const sizeError = "演奏记录不能为空，最多 256 KiB";

async function readFile(file: File) {
  if (!/\.btake$/i.test(file.name)) throw new Error("请选择 .btake 演奏记录");
  if (!file.size || file.size > limit) throw new Error(sizeError);
  const bytes = await file.slice(0, limit + 1).arrayBuffer();
  if (bytes.byteLength !== file.size) throw new Error("演奏记录读取不完整");
  try {
    // Keep an initial BOM visible so that invalid input isn't silently rewritten.
    return new TextDecoder("utf-8", { fatal: true, ignoreBOM: true }).decode(
      bytes,
    );
  } catch {
    throw new Error("演奏记录必须是 UTF-8 无 BOM 文本");
  }
}

export async function takeText(input: File | string) {
  const text = typeof input === "string" ? input : await readFile(input);
  if (!text || new TextEncoder().encode(text).length > limit)
    throw new Error(sizeError);
  if (text.charCodeAt(0) === 0xfeff || /[\uD800-\uDFFF]/u.test(text))
    throw new Error("演奏记录必须是 UTF-8 无 BOM 文本");
  return text;
}

export async function validateTake(input: File | string, send: StreamBridge) {
  const text = await takeText(input);
  // The actual replay compiler checks the score, digest, versions, seed,
  // timing and voice budget. Do not start playback or render the entire take.
  const id = await openSession(send, text, true);
  const closed = await send({ op: "close", id, save: false });
  if (!(closed instanceof ArrayBuffer) || closed.byteLength !== 0)
    throw new Error("无法确认演奏检查已结束");
  const take = JSON.parse(text);
  if (
    take?.format !== "beaver.take/1" ||
    typeof take.source !== "string" ||
    !Number.isSafeInteger(take.frames) ||
    !Array.isArray(take.events)
  )
    throw new Error("无法读取演奏信息");
  return {
    text,
    score: take.source as string,
    seconds: take.frames / 48000,
    events: take.events.length,
  };
}
