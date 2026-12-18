import { useState } from "react";
import { errorMessage } from "../notification-state";
import type { MixPosition } from "./live-session";
import {
  bus,
  busNames,
  editMixer,
  type Bus,
  type Mixer,
} from "./performance-controls";

function Fader({
  label,
  value,
  change,
  duration = false,
}: {
  label: string;
  value: number;
  change?: (value: number) => void;
  duration?: boolean;
}) {
  return (
    <label>
      {label}{" "}
      <output>
        {value}
        {duration ? " ms" : "%"}
      </output>
      <input
        type="range"
        min={duration ? 50 : 0}
        max={duration ? 2000 : 100}
        disabled={!change}
        value={value}
        onChange={(e) => change?.(e.target.valueAsNumber)}
      />
    </label>
  );
}

export function MixerControls({
  source,
  mixer,
  change,
}: {
  source: string;
  mixer?: Mixer;
  change?: (text: string) => void;
}) {
  const [failure, setFailure] = useState("");
  function apply(edit: Parameters<typeof editMixer>[1]) {
    try {
      change?.(editMixer(source, edit));
      setFailure("");
    } catch (e) {
      setFailure(errorMessage(e));
    }
  }
  if (!change && !mixer) return null;
  const names = { ...busNames, duck: "配乐避让", recover: "恢复时间" };
  return (
    <details className="music-studio">
      <summary>分组混音 · {mixer ? "配乐 / 环境声 / 音效" : "未启用"}</summary>
      {mixer && (
        <div className="music-parameters">
          {([...bus.options, "duck", "recover"] as const).map((key) => (
            <Fader
              key={key}
              label={names[key]}
              duration={key === "recover"}
              value={mixer[key]}
              change={change ? (value) => apply({ key, value }) : undefined}
            />
          ))}
        </div>
      )}
      <div className="music-line">
        {change && (
          <button onClick={() => apply(mixer ? "disable" : "enable")}>
            {mixer ? "移除分组混音" : "启用分组混音"}
          </button>
        )}
        <small>
          {mixer
            ? "音效起音时压低配乐，幅度随音效音量变化。小节试听只应用分组音量；在「实演与记录」中听避让和恢复。"
            : "分别调节配乐、风雨和交互音效。启用后可用游戏信号控制音量。"}
        </small>
      </div>
      {failure && <div role="alert">{failure}</div>}
    </details>
  );
}

// Keep drag feedback immediate; the measured positions remain separate from
// manual input since an accepted game binding can also move a fader.
export function LiveMixer({
  position,
  send,
}: {
  position: MixPosition;
  send?: (bus: Bus, value: number) => void;
}) {
  const [manual, setManual] = useState<Partial<Record<Bus, number>>>({});
  const percent = (key: keyof MixPosition) => Math.round(position[key] * 100);
  return (
    <div>
      <div className="music-line">
        <strong>当前混音</strong>
        {bus.options.map((key) => (
          <span key={key}>
            {busNames[key]} {percent(key)}%
          </span>
        ))}
        <span>配乐避让 {percent("duck")}%</span>
      </div>
      {send && (
        <div className="music-parameters">
          {bus.options.map((key) => (
            <Fader
              key={key}
              label={"手动" + busNames[key]}
              value={manual[key] ?? percent(key)}
              change={(value) => {
                setManual((prev) => ({ ...prev, [key]: value }));
                send(key, value / 100);
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}
