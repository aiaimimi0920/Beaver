import { useId, useState } from "react";
import { type Cue, surfaces, timing } from "./performance-controls";

export function StrikePad({
  cues,
  ready,
  send,
}: {
  cues: Cue[];
  ready: boolean;
  send: (hit: { event: string; force: number; pan: number }) => void;
}) {
  const [force, setForce] = useState(100);
  const [pan, setPan] = useState(0);
  const id = useId();
  const direction =
    pan === 0 ? "不偏移" : (pan < 0 ? "左 " : "右 ") + Math.abs(pan) + "%";
  const contacts = cues.filter((cue) => "impact" in cue);
  if (!contacts.length) return null;
  return (
    <div role="group" aria-label="动态敲击">
      <div className="music-parameters">
        <label htmlFor={id + "-force"}>
          敲击力度 <output>{force}%</output>
          <input
            id={id + "-force"}
            aria-label="敲击力度"
            aria-valuetext={force + "%"}
            type="range"
            min={1}
            max={100}
            value={force}
            onChange={(e) => setForce(e.target.valueAsNumber)}
          />
        </label>
        <label htmlFor={id + "-pan"}>
          声像偏移 <output>{direction}</output>
          <input
            id={id + "-pan"}
            aria-label="声像偏移"
            aria-valuetext={direction}
            type="range"
            min={-100}
            max={100}
            value={pan}
            onChange={(e) => setPan(e.target.valueAsNumber)}
          />
        </label>
      </div>
      <div className="music-line">
        {contacts.map(({ event, impact, grid }) => (
          <button
            key={event}
            disabled={!ready}
            onClick={() => send({ event, force: force / 100, pan: pan / 100 })}
          >
            敲击 {event} · {surfaces[impact]} · {timing[grid]}
          </button>
        ))}
        <button
          disabled={force === 100 && pan === 0}
          onClick={() => {
            setForce(100);
            setPan(0);
          }}
        >
          恢复原力度与声像
        </button>
      </div>
      <small>
        滑杆只影响这里的「敲击」按钮。上方音效和游戏绑定仍按原谱发声。
      </small>
    </div>
  );
}
