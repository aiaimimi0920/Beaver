import { useState } from "react";
import { errorMessage } from "../notification-state";
import { InstrumentControls } from "./InstrumentControls";
import { editStudio, studioControls, type Control } from "./studio-controls";

export function StudioControls({
  source,
  change,
  solo,
  stopSolo,
}: {
  source: string;
  change?: (text: string) => void;
  solo?: (id: string) => void;
  stopSolo?: () => void;
}) {
  const [selected, select] = useState("");
  const [failure, setFailure] = useState("");
  const score = studioControls(source);
  if (!score) return null;
  const { studio } = score;
  const index = Math.max(
    0,
    studio.instruments.findIndex((p) => p.id === selected),
  );
  const patch = studio.instruments[index]!;
  const bow = patch.model === "bowed";
  const choices = studio.instruments.map(({ id }) => (
    <option key={id} value={id}>
      {id}
    </option>
  ));
  function edit(key: Control, value: number | string) {
    if (!change) return;
    try {
      change(editStudio(source, key, value, index));
      setFailure("");
    } catch (error) {
      setFailure(errorMessage(error));
    }
  }
  function slider(
    label: string,
    key: Control,
    value: number,
    min = 0,
    max = 100,
    unit = "%",
  ) {
    return (
      <label>
        {label}{" "}
        <output>
          {value}
          {unit}
        </output>
        <input
          type="range"
          aria-label={label}
          min={min}
          max={max}
          value={value}
          disabled={!change}
          onChange={(e) => edit(key, e.target.valueAsNumber)}
        />
      </label>
    );
  }
  return (
    <details className="music-studio">
      <summary>
        声音设计 · {score.lead} 主奏 · {studio.pickup.instrument} 拾取 · 风{" "}
        {studio.wind}% · 雨 {studio.rain}%
      </summary>
      <div className="music-line">
        <label>
          主奏{" "}
          <select
            value={score.lead}
            disabled={!change}
            onChange={(e) => edit("lead", e.target.value)}
          >
            {choices}
          </select>
        </label>
        <label>
          拾取{" "}
          <select
            value={studio.pickup.instrument}
            disabled={!change}
            onChange={(e) => edit("instrument", e.target.value)}
          >
            {choices}
          </select>
        </label>
        <label>
          查看乐器{" "}
          <select
            value={patch.id}
            onChange={(e) => {
              stopSolo?.();
              select(e.target.value);
              setFailure("");
            }}
          >
            {choices}
          </select>
        </label>
        <label>
          模型{" "}
          <select
            value={patch.model}
            disabled={!change}
            onChange={(e) => edit("model", e.target.value)}
          >
            <option value="string">拨弦</option>
            <option value="bowed">弓弦</option>
            <option value="bell">钟体</option>
            <option value="fm">调频</option>
          </select>
        </label>
      </div>
      <InstrumentControls
        key={JSON.stringify([source, patch.id, !!change])}
        source={source}
        id={patch.id}
        solo={solo}
        apply={
          change
            ? (text, id) => {
                change(text);
                select(id);
                setFailure("");
              }
            : undefined
        }
      />
      <div className="music-parameters">
        {slider("起音", "attack", patch.attack, 1, 400, " ms")}
        {slider(
          bow ? "弓压回落" : "衰减",
          "decay",
          patch.decay,
          25,
          6000,
          " ms",
        )}
        {slider("释音", "release", patch.release, 4, 600, " ms")}
        {slider(
          bow ? "运弓位置" : patch.model === "fm" ? "调制深度" : "激励位置",
          "position",
          patch.position,
          1,
          99,
        )}
        {slider(
          bow ? "琴体刚性" : patch.model === "fm" ? "调制频比" : "材料刚性",
          "material",
          patch.material,
        )}
        {slider("明亮度", "brightness", patch.brightness)}
        {bow &&
          slider("揉弦深度", "vibrato", patch.vibrato ?? 18, 0, 40, " 音分")}
        {slider("增益", "gain", patch.gain, 1, 150)}
        {slider("声像", "pan", patch.pan, -100, 100)}
      </div>
      <div className="music-parameters">
        {slider("风声", "wind", studio.wind)}
        {slider("雨声", "rain", studio.rain)}
        {slider("反射距离", "size", studio.room.size, 1, 60, " m")}
        {slider("反射量", "mix", studio.room.mix)}
        {slider("高频阻尼", "damping", studio.room.damping)}
        {slider("拾取间隔", "spacing", studio.pickup.spacing, 0, 120, " ms")}
        {slider("拾取八度", "octave", studio.pickup.octave, 0, 2, "")}
      </div>
      {failure && <div role="alert">{failure}</div>}
      {bow && (
        <small>
          用长音听弓弦：运弓位置从琴桥到指板，越靠琴桥泛音越丰富。揉弦在起音后渐入，设为
          0 可拉直音。
          {change &&
            patch.vibrato !== undefined &&
            "切换到其他模型会移除这件乐器的揉弦设置。"}
        </small>
      )}
      <small>
        反射作用于主奏、拾取、附加轨和命名音效。
        {change
          ? "修改参数会停止播放，可重新试听或对比已保存版。"
          : "当前版本只读。"}
      </small>
    </details>
  );
}
