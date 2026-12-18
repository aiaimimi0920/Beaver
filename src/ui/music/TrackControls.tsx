import { useState } from "react";
import { type Mode } from "./audition";
import { layers, variations } from "./performance-controls";
import { trackPanel, trackPreview, type TrackPanel } from "./track-edits";
import { TrackForm } from "./TrackForm";

export type TrackListen = (
  index: number,
  bar: number,
  mode: Mode,
  omit: boolean,
) => void;
type Props = {
  source: string;
  bar: number;
  mode: Mode;
  change?: (text: string) => void;
  listen?: TrackListen;
};

export function TrackControls(props: Props) {
  const panel = trackPanel(props.source);
  if (!panel || (!props.change && !panel.tracks.length)) return null;
  if (typeof window === "undefined" || !window.beaver?.music?.edit) return null;
  return (
    <details className="music-studio">
      <summary>附加轨设计 · {panel.tracks.length} / 6</summary>
      <TrackList
        key={JSON.stringify([props.source, !!props.change])}
        panel={panel}
        {...props}
      />
    </details>
  );
}

function TrackList({
  source,
  bar,
  mode,
  change,
  listen,
  panel,
}: Props & { panel: TrackPanel }) {
  const [index, select] = useState<number>();
  const { tracks } = panel;
  if (change && index !== undefined)
    return (
      <TrackForm
        source={source}
        index={index}
        panel={panel}
        change={change}
        cancel={() => select(undefined)}
      />
    );
  return (
    <>
      {tracks.map((row, i) => {
        const target = trackPreview(panel, i, bar, mode);
        return (
          <div key={i} className="music-line">
            <strong>
              第 {i + 1} 轨 · {row.voice}
            </strong>
            <span>
              {row.section === "all" ? "全曲" : row.section} ·{" "}
              {layers[row.layer]} · {variations[row.variation]} · {row.pulses}{" "}
              音 × {row.length} 格 · {row.level}%
            </span>
            {change && (
              <button onClick={() => select(i)}>编辑附加轨 {i + 1}</button>
            )}
            {target && listen && (
              <>
                <span>
                  第 {target.bar + 1} 小节 ·{" "}
                  {target.mode === "explore" ? "探索" : "紧张"}
                </span>
                <button
                  onClick={() => listen(i, target.bar, target.mode, false)}
                >
                  试听含第 {i + 1} 轨
                </button>
                <button
                  onClick={() => listen(i, target.bar, target.mode, true)}
                >
                  试听不含第 {i + 1} 轨
                </button>
              </>
            )}
          </div>
        );
      })}
      {change && tracks.length < 6 && (
        <button onClick={() => select(tracks.length)}>添加附加轨</button>
      )}
      {tracks.length > 0 && (
        <small>
          {panel.silent
            ? "附加轨强度或配乐音量为零，调高后可试听。"
            : "对比只播放一个小节，保留其余编曲。若当前小节不在指定乐段，会从该乐段开头试听。"}
        </small>
      )}
    </>
  );
}
