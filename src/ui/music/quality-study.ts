import type { Action } from "./live-session";
import type { Report } from "./quality-report";
import { clockVersion, voiceVersion } from "./take-comparison";
import { takeText } from "./take-import";

type Inputs = [number, Action][];
export type Study = {
  label: string;
  button: string;
  frames: number;
  events: Inputs;
};

// Use only timelines checked against the actual score by readQuality.
// The replay compiler owns quantization, chord selection, jumps and ducking.
export function cueStudies(cue: Report["cues"][number]): Study[] {
  return [false, true].map((trigger) => {
    const button = trigger ? "有音效" : "无音效";
    const events: Inputs = [[0, { state: "tension" }]];
    if (trigger) events.push([cue.requestFrame, { trigger: cue.event }]);
    return {
      label: "音效 " + cue.event + " · " + button,
      button,
      frames: cue.attackFrame + 28800,
      events,
    };
  });
}

export function bindingStudies(row: Report["bindings"][number]): Study[] {
  return [null, 0, 1].map((value) => {
    const button = value === null ? "不发送" : "输入 " + value;
    const events: Inputs = [];
    if (row.state === "explore") events.push([0, { state: "tension" }]);
    // binding_quality measures an effects fader without a cue by injecting
    // the same pickup on every side, before the binding at that exact frame.
    if (row.target === "effects" && !row.cue)
      events.push([row.requestFrame, { trigger: "pickup" }]);
    if (value !== null)
      events.push([
        row.requestFrame,
        { binding: { signal: row.signal, value } },
      ]);
    return {
      label: "绑定 " + row.signal + " · " + button,
      button,
      frames: row.boundaryFrame + 28800,
      events,
    };
  });
}

export function transitionStudy(report: Report): Study {
  const events: Inputs = [];
  for (const [index, state] of (["tension", "explore"] as const).entries()) {
    // Round absolute bar boundaries, not one bar multiplied by its index.
    const boundary = Math.floor(((index + 1) * 240 * report.rate) / report.bpm);
    const frame = boundary - report.rate / 10;
    events.push([frame, { state }], [frame, { trigger: "pickup" }]);
  }
  return {
    label: "探索 → 紧张 → 探索（含拾取）",
    button: "复听三小节切换",
    frames: report.live.frames,
    events,
  };
}

// Author control data, never samples. Session::replay must accept this exact
// text before any playback, and only a completed replay can become a draft.
export async function studyTake(source: string, study: Study) {
  const score = JSON.parse(source);
  const hash = await crypto.subtle.digest(
    "SHA-256",
    new TextEncoder().encode(source),
  );
  const revision = Array.from(new Uint8Array(hash), (v) =>
    v.toString(16).padStart(2, "0"),
  ).join("");
  return takeText(
    JSON.stringify({
      format: "beaver.take/1",
      engine: clockVersion(score, study.events),
      models: voiceVersion(score),
      rate: 48000,
      seed: score.format === "beaver.music/1" ? 0 : score.studio.seed,
      revision,
      source,
      frames: study.frames,
      events: study.events,
    }),
  );
}
