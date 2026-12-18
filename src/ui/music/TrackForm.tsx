import { useState } from "react";
import { layers, variations, type Track } from "./performance-controls";
import {
  editTrack,
  shiftedVariations,
  type TrackChange,
  type TrackPanel,
} from "./track-edits";
import { useDraftEdit } from "./use-draft-edit";

const ranges = [
  ["pulses", "起音数", 1, 16, " 次"],
  ["length", "音长", 1, 16, " 格"],
  ["rotation", "起音偏移", 0, 15, " 格"],
  ["register", "音域上移", 0, 2, " 八度"],
  ["level", "轨道音量", 1, 100, "%"],
] as const;

type Props = {
  source: string;
  index: number;
  panel: TrackPanel;
  change: (text: string) => void;
  cancel: () => void;
};

export function TrackForm({ source, index, panel, change, cancel }: Props) {
  const original = panel.tracks[index];
  const [value, set] = useState<Track>(
    original ?? {
      voice: panel.voices[0]!,
      section: "all",
      layer: "tension",
      variation: "fixed",
      pulses: 4,
      rotation: 2,
      length: 2,
      degrees: [0, 2, 1, 2],
      register: 1,
      level: 44,
    },
  );
  const [allowReseed, allow] = useState(false);
  const shifted = shiftedVariations(panel.tracks, index);
  const { failure, busy, submit } = useDraftEdit();
  const over = value.length * value.pulses > 32;
  const steps = Array.from({ length: 16 }, (_, i) => i)
    .filter(
      (i) =>
        (((i + 16 - value.rotation) % 16) * value.pulses) % 16 < value.pulses,
    )
    .map((i) => i + 1);
  function apply(op: TrackChange) {
    void submit(() => editTrack(source, op, window.beaver.music!.edit), change);
  }
  function choice(
    key: "voice" | "section" | "layer" | "variation",
    label: string,
    options: [string, string][],
  ) {
    return (
      <label>
        {label}{" "}
        <select
          value={value[key]}
          disabled={busy}
          onChange={(e) => set({ ...value, [key]: e.target.value })}
        >
          {options.map(([id, text]) => (
            <option key={id} value={id}>
              {text}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <>
      <strong>
        {original ? "编辑" : "添加"}第 {index + 1} 轨
      </strong>
      {panel.first && <small>首次添加会建立覆盖全曲的 main 乐段。</small>}
      <div className="music-line">
        {choice(
          "voice",
          "轨道乐器",
          panel.voices.map((id) => [id, id]),
        )}
        {choice("section", "生效乐段", [
          ["all", "全曲"],
          ...panel.sections.map((id): [string, string] => [id, id]),
        ])}
        {choice("layer", "生效状态", Object.entries(layers))}
        {choice("variation", "选音方式", Object.entries(variations))}
      </div>
      <div className="music-parameters">
        {ranges.map(([key, title, min, max, unit]) => (
          <label key={key}>
            {title}{" "}
            <output>
              {value[key]}
              {unit}
            </output>
            <input
              type="range"
              min={min}
              max={max}
              value={value[key]}
              aria-label={title}
              aria-valuetext={value[key] + unit}
              disabled={busy}
              onChange={(e) => set({ ...value, [key]: e.target.valueAsNumber })}
            />
          </label>
        ))}
      </div>
      {over ? (
        <div role="alert">
          起音数 × 音长为 {value.pulses * value.length}，不能超过 32 格。
        </div>
      ) : (
        <small>起音位置：第 {steps.join("、")} 格。音符在小节末截断。</small>
      )}
      <div className="music-line">
        <span>
          {value.variation === "fixed" ? "循环音序" : "变奏候选音"} ·{" "}
          {value.degrees.length} / 16
        </span>
        {value.degrees.map((degree, i) => (
          <select
            key={i}
            aria-label={"轨道第 " + (i + 1) + " 音"}
            disabled={busy}
            value={degree}
            onChange={(e) => {
              const degrees = [...value.degrees];
              degrees[i] = Number(e.target.value);
              set({ ...value, degrees });
            }}
          >
            {["根音", "三音", "五音"].map((text, j) => (
              <option key={j} value={j}>
                {text}
              </option>
            ))}
          </select>
        ))}
        <button
          disabled={busy || value.degrees.length === 16}
          onClick={() => set({ ...value, degrees: [...value.degrees, 0] })}
        >
          加一音
        </button>
        <button
          disabled={busy || value.degrees.length === 1}
          onClick={() => set({ ...value, degrees: value.degrees.slice(0, -1) })}
        >
          去掉末音
        </button>
      </div>
      <div className="music-line">
        <button
          disabled={busy || over}
          onClick={() =>
            apply(original ? { index, update: value } : { add: value })
          }
        >
          应用附加轨到草稿
        </button>
        <button onClick={cancel}>取消</button>
      </div>
      {original && (
        <div className="music-line">
          {shifted.length > 0 && (
            <label>
              <input
                type="checkbox"
                checked={allowReseed}
                disabled={busy}
                onChange={(e) => allow(e.target.checked)}
              />
              确认移除会改变后续第 {shifted.join("、")} 轨的变奏种子
            </label>
          )}
          <button
            disabled={busy || (shifted.length > 0 && !allowReseed)}
            onClick={() => apply({ index, remove: true, allowReseed })}
          >
            移除附加轨 {index + 1}
          </button>
        </div>
      )}
      {failure && <div role="alert">{failure}</div>}
    </>
  );
}
