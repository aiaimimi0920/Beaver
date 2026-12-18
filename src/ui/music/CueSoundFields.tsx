import { useRef } from "react";
import {
  surfaces,
  type Cue,
  type Gesture,
  type Impact,
} from "./performance-controls";

type Props = {
  value: Cue;
  set: (value: Cue) => void;
  voices: string[];
  pickup: string;
  disabled: boolean;
};

export function CueSoundFields({
  value,
  set,
  voices,
  pickup,
  disabled,
}: Props) {
  // Keep the other shape only for this open form. Switching back before
  // applying must not reset the user's voicing or contact parameters.
  const other = useRef<Cue | undefined>(undefined);
  function toggle() {
    const { event, grid, level } = value;
    const next: Cue =
      other.current ??
      ("voice" in value
        ? {
            event,
            grid,
            level,
            impact: "wood",
            hz: 420,
            hardness: 65,
            position: 23,
            decay: 115,
            pan: 0,
          }
        : {
            event,
            grid,
            level,
            voice: pickup,
            degrees: [0, 2, 1],
            register: 1,
            gap: 35,
          });
    other.current = value;
    set({ ...next, event, grid, level });
  }

  function parameter<T extends Cue>(
    row: T,
    key: keyof T & string,
    title: string,
    min: number,
    max: number,
    unit = "%",
  ) {
    const n = Number(row[key]);
    return (
      <label>
        {title}{" "}
        <output>
          {n}
          {unit}
        </output>
        <input
          type="range"
          aria-label={"音效" + title}
          aria-valuetext={n + unit}
          value={n}
          min={min}
          max={max}
          disabled={disabled}
          onChange={(e) => set({ ...row, [key]: e.target.valueAsNumber })}
        />
      </label>
    );
  }

  return (
    <>
      <div className="music-line">
        <label>
          发声方式{" "}
          <select
            disabled={disabled}
            value={"impact" in value ? "impact" : "voice"}
            onChange={toggle}
          >
            <option value="voice">和弦三音</option>
            <option value="impact">单次敲击</option>
          </select>
        </label>
        {"impact" in value ? (
          <label>
            敲击材质{" "}
            <select
              disabled={disabled}
              value={value.impact}
              onChange={(e) =>
                set({ ...value, impact: e.target.value as Impact["impact"] })
              }
            >
              {Object.entries(surfaces).map(([key, name]) => (
                <option key={key} value={key}>
                  {name}
                </option>
              ))}
            </select>
          </label>
        ) : (
          <>
            <label>
              音效乐器{" "}
              <select
                value={value.voice}
                disabled={disabled}
                onChange={(e) => set({ ...value, voice: e.target.value })}
              >
                {voices.map((voice) => (
                  <option key={voice}>{voice}</option>
                ))}
              </select>
            </label>
            {value.degrees.map((degree, i) => (
              <label key={i}>
                第 {i + 1} 音{" "}
                <select
                  value={degree}
                  disabled={disabled}
                  onChange={(e) => {
                    const degrees: Gesture["degrees"] = [...value.degrees];
                    degrees[i] = Number(e.target.value);
                    set({ ...value, degrees });
                  }}
                >
                  {["根音", "三音", "五音"].map((label, n) => (
                    <option key={n} value={n}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            ))}
          </>
        )}
      </div>
      <div className="music-parameters">
        {"impact" in value ? (
          <>
            {parameter(value, "hz", "共振频率", 80, 2400, " Hz")}
            {parameter(value, "hardness", "接触硬度", 0, 100)}
            {parameter(value, "position", "敲击位置", 1, 99)}
            {parameter(value, "decay", "衰减", 15, 500, " ms")}
            {parameter(value, "pan", "声像", -100, 100)}
          </>
        ) : (
          <>
            {parameter(value, "register", "上移", 0, 2, " 八度")}
            {parameter(value, "gap", "音间隔", 0, 120, " ms")}
          </>
        )}
        {parameter(value, "level", "音量", 1, 100)}
      </div>
      {"impact" in value && (
        <small>
          敲击不随和弦移调。硬度越高，起音越短、高频越强。房间反射和音效组仍生效。
        </small>
      )}
    </>
  );
}
