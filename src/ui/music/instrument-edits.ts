import { draftSource, editDraft, type Edit } from "./draft-edit";
import { performanceControls } from "./performance-controls";
import { studioControls } from "./studio-controls";

export type InstrumentChange =
  | { clone: string; slot?: string }
  | { slot: string; to: string }
  | { remove: true };

export function instrumentPanel(source: string) {
  const score = studioControls(source);
  if (!score) return;
  const raw = JSON.parse(source);
  const program = performanceControls(source);
  if (
    (!program && "performance" in raw) ||
    !Array.isArray(raw.bars) ||
    !raw.bars.length ||
    raw.bars.length > 32
  )
    return;
  const voices = score.studio.instruments.map((v) => v.id);
  const pickup = score.studio.pickup.instrument;
  const roles = [
    { slot: "lead", label: "主奏", voice: score.lead },
    { slot: "pickup", label: "拾取", voice: pickup },
    ...(program?.tracks ?? []).map(({ voice }, i) => ({
      slot: "track:" + i,
      label: "附加轨 " + (i + 1),
      voice,
    })),
    ...(program?.cues ?? [])
      .filter((c) => "voice" in c)
      .map(({ voice, event }) => ({
        slot: "cue:" + event,
        label: "音效 " + event,
        voice,
      })),
  ];
  if (
    new Set(voices).size !== voices.length ||
    roles.some((r) => !voices.includes(r.voice))
  )
    return;
  return { voices, roles, pickup, muted: program?.mixer?.effects === 0 };
}

export async function editInstrument(
  source: string,
  from: string,
  change: InstrumentChange,
  edit: Edit,
) {
  const panel = instrumentPanel(source);
  if (!panel || !panel.voices.includes(from))
    throw new Error("请检查 v2 乐谱和乐器引用。");
  const expected = draftSource(source);
  const bank = expected.studio.instruments;
  const index = panel.voices.indexOf(from);
  const roles = panel.roles.filter((r) => r.voice === from);
  const edits: unknown[] = [];
  let selected = from;
  if ("remove" in change) {
    if (roles.length) throw new Error("仍有声部在使用这件乐器，请先改派。");
    bank.splice(index, 1);
    selected = expected.lead;
    edits.push({ removeInstrument: from });
  } else {
    const to = "clone" in change ? change.clone : change.to;
    if ("clone" in change) {
      if (!/^[A-Za-z0-9_]{1,24}$/.test(to))
        throw new Error("乐器名限 1–24 个英文字母、数字或下划线。");
      if (panel.voices.includes(to)) throw new Error("乐器名已存在：" + to);
      if (bank.length >= 12) throw new Error("最多 12 件乐器。");
      bank.push({ ...bank[index], id: to });
      edits.push({ cloneInstrument: { from, id: to } });
      selected = to;
    } else if (from === to || !panel.voices.includes(to)) {
      throw new Error("请选择另一件现有乐器。");
    }
    const { slot } = change;
    if (slot !== undefined) {
      if (!roles.some((r) => r.slot === slot))
        throw new Error("用途与当前乐器不符，请重新选择。");
      if (slot === "lead") expected.lead = to;
      else if (slot === "pickup") expected.studio.pickup.instrument = to;
      else if (slot.startsWith("track:"))
        expected.performance.tracks[Number(slot.slice(6))].voice = to;
      else
        expected.performance.cues.find(
          (c: { event: string }) => c.event === slot.slice(4),
        ).voice = to;
      edits.push({ assignVoice: { slot, from, to } });
    }
  }
  const text = await editDraft(source, expected, edits, edit);
  if (!instrumentPanel(text)) throw new Error("乐器修改回执无效。");
  return { text, selected };
}

// Use the score's own three-note gesture and room. Only the renderer receives
// this temporary assignment; neither the document nor its revision changes.
export async function soloSource(source: string, id: string, edit: Edit) {
  const panel = instrumentPanel(source);
  if (!panel || !panel.voices.includes(id))
    throw new Error("没有找到要试听的乐器。");
  if (panel.muted) throw new Error("音效组已静音，请先调高音效音量。");
  if (panel.pickup === id) return source;
  return (
    await editInstrument(source, panel.pickup, { slot: "pickup", to: id }, edit)
  ).text;
}
