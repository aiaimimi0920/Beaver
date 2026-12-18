import { useState } from "react";
import { errorMessage } from "../notification-state";
import { BindingControls } from "./BindingControls";
import { CueControls, type CueAudition } from "./CueControls";
import { MixerControls } from "./MixerControls";
import {
  editPerformance,
  layers,
  performanceControls,
  surfaces,
  timing,
  variations,
  type EditKey,
} from "./performance-controls";

export function PerformanceControls({
  source,
  bar,
  change,
  audition,
  trigger,
}: {
  source: string;
  bar: number;
  change?: (text: string) => void;
  audition?: CueAudition;
  trigger?: (name: string) => void;
}) {
  const [failure, setFailure] = useState("");
  const data = performanceControls(source);
  const designer = change ? (
    <CueControls source={source} change={change} audition={audition} />
  ) : null;
  if (!data) return designer;
  function edit(key: EditKey, value: string | number, index = 0) {
    if (!change) return;
    try {
      change(editPerformance(source, key, value, index));
      setFailure("");
    } catch (error) {
      setFailure(errorMessage(error));
    }
  }
  function choice(
    key: EditKey,
    index: number,
    title: string,
    current: string,
    labels: Record<string, string>,
  ) {
    return (
      <select
        value={current}
        disabled={!change}
        aria-label={title}
        onChange={(e) => edit(key, e.target.value, index)}
      >
        {Object.entries(labels).map(([v, label]) => (
          <option key={v} value={v}>
            {label}
          </option>
        ))}
      </select>
    );
  }
  return (
    <>
      <div className="music-line">
        <span>乐段 · {data.timeline[bar % data.timeline.length]}</span>
        {data.cues.map((cue, i) => (
          <button
            key={i}
            title={
              "voice" in cue
                ? cue.voice
                : surfaces[cue.impact] + " · " + cue.hz + " Hz"
            }
            disabled={!trigger}
            onClick={() => trigger?.(cue.event)}
          >
            {cue.event} · {timing[cue.grid]}
          </button>
        ))}
      </div>
      <details className="music-studio">
        <summary>
          编曲与互动 · {data.tracks.length} 条附加轨 ·{" "}
          {data.sections.map((s) => s.name + " × " + s.bars).join(" → ")}
        </summary>
        <div className="music-line">
          <label>
            附加轨强度 {data.intensity}%
            <input
              type="range"
              min={0}
              max={100}
              disabled={!change}
              value={data.intensity}
              onChange={(e) => edit("intensity", e.target.valueAsNumber)}
            />
          </label>
        </div>
        {data.tracks.map((track, i) => (
          <div className="music-line" key={i}>
            <span>
              {i + 1} · {track.voice} ·{" "}
              {track.section === "all" ? "全曲" : track.section}
            </span>
            {choice(
              "layer",
              i,
              "轨道 " + (i + 1) + " 的状态",
              track.layer,
              layers,
            )}
            {choice(
              "variation",
              i,
              "轨道 " + (i + 1) + " 的演奏",
              track.variation,
              variations,
            )}
            <label>
              节奏偏移 {track.rotation} 格
              <input
                type="range"
                min={0}
                max={15}
                disabled={!change}
                value={track.rotation}
                onChange={(e) => edit("rotation", e.target.valueAsNumber, i)}
              />
            </label>
          </div>
        ))}
        <div className="music-line">
          {data.cues.map(({ event, grid }, i) => (
            <label key={i}>
              {event} {choice("grid", i, event + " 起音", grid, timing)}
            </label>
          ))}
        </div>
        <small>
          即时反馈不等拍。三音随起音和弦，敲击保持固定频率。
          {change ? "修改会停止试听。" : "当前版本只读。"}
        </small>
        {failure && <div role="alert">{failure}</div>}
      </details>
      {designer}
      <MixerControls source={source} mixer={data.mixer} change={change} />
      <BindingControls
        key={source}
        source={source}
        change={change}
        rules={data.bindings}
        mixer={!!data.mixer}
        sections={data.sections.map((s) => s.name)}
        events={data.cues.map((c) => c.event)}
      />
    </>
  );
}
