import { useState } from "react";
import { backingPanel, editBacking, fullBacking } from "./backing-edits";
import { useDraftEdit } from "./use-draft-edit";
import type { Mode } from "./audition";
import type { Edit } from "./draft-edit";
import type { Backing } from "./performance-controls";

type Props = {
  source: string;
  change?: (text: string) => void;
  stop: () => void;
  listen: (
    mode: Mode,
    prepare?: (text: string, edit: Edit) => Promise<string>,
  ) => void;
};
const modes = { explore: "探索", tension: "紧张" };
const parts: Record<string, string> = {
  pad: "铺底",
  bass: "贝斯",
  pluck: "琶音",
  drums: "鼓组",
};

export function BackingControls(props: Props) {
  const panel = backingPanel(props.source);
  if (
    !panel ||
    (!panel.levels && !props.change) ||
    typeof window === "undefined" ||
    !window.beaver?.music?.edit
  )
    return null;
  return (
    <details className="music-studio">
      <summary>
        基础伴奏 · {panel.levels ? "自定义" : "默认"}
        {panel.levels?.tension.drums === 0 ? " · 紧张鼓组静音" : ""}
      </summary>
      <Form
        key={JSON.stringify([props.source, !!props.change])}
        {...props}
        panel={panel}
      />
    </details>
  );
}

function Form({
  source,
  change,
  stop,
  listen,
  panel,
}: Props & {
  panel: NonNullable<ReturnType<typeof backingPanel>>;
}) {
  const [pending, set] = useState(panel.levels);
  const levels = pending ?? fullBacking;
  const { submit, busy, failure } = useDraftEdit();
  const changed = JSON.stringify(panel.levels) !== JSON.stringify(pending);
  function stage(next: Backing | undefined) {
    stop();
    set(next);
  }
  function apply() {
    if (!change) return;
    stop();
    void submit(
      () => editBacking(source, pending, window.beaver.music!.edit),
      change,
    );
  }
  return (
    <>
      <small>
        100% 保留原声部，0%
        静音。只调整内置伴奏，保留主旋律、附加轨、环境声和音效。探索没有鼓组。
      </small>
      {(["explore", "tension"] as const).map((mode) => {
        const title = modes[mode];
        const group = levels[mode];
        const altered =
          JSON.stringify(group) !==
          JSON.stringify((panel.levels ?? fullBacking)[mode]);
        return (
          <div key={mode} role="group" aria-label={title + "基础伴奏"}>
            <div className="music-line">
              <strong>{title}</strong>
              {change && (
                <button
                  disabled={busy || Object.values(group).every((v) => v === 0)}
                  onClick={() =>
                    stage({
                      ...levels,
                      [mode]:
                        mode === "explore"
                          ? { pad: 0, bass: 0, pluck: 0 }
                          : { pad: 0, bass: 0, pluck: 0, drums: 0 },
                    })
                  }
                >
                  静音{title}伴奏
                </button>
              )}
              {!panel.silent && (
                <>
                  <button disabled={busy} onClick={() => listen(mode)}>
                    试听{title}原编曲
                  </button>
                  {change && (
                    <button
                      disabled={busy || !altered}
                      onClick={() =>
                        listen(mode, (text, edit) =>
                          editBacking(text, pending, edit),
                        )
                      }
                    >
                      预听{title}调整
                    </button>
                  )}
                </>
              )}
            </div>
            <div className="music-parameters">
              {Object.entries(group).map(([name, value]) => (
                <label key={name}>
                  {parts[name]}
                  <output>{value}%</output>
                  <input
                    type="range"
                    aria-label={title + parts[name]}
                    min={0}
                    max={100}
                    disabled={!change || busy}
                    value={value}
                    onChange={(e) =>
                      stage({
                        ...levels,
                        [mode]: { ...group, [name]: e.target.valueAsNumber },
                      })
                    }
                  />
                </label>
              ))}
            </div>
          </div>
        );
      })}
      {panel.silent && <small>配乐推子为零，调高后可试听。</small>}
      {change && (
        <>
          <div className="music-line">
            <button disabled={busy || !changed} onClick={apply}>
              应用伴奏到草稿
            </button>
            <button
              disabled={busy || !pending}
              onClick={() => stage(undefined)}
            >
              恢复默认伴奏
            </button>
            {changed && (
              <button disabled={busy} onClick={() => stage(panel.levels)}>
                撤销本次调整
              </button>
            )}
          </div>
          <small>
            {changed
              ? pending
                ? "调整尚未应用。"
                : "待移除自定义设置，恢复全部声部。"
              : ""}
            预听只播所选小节。请先应用再改其他乐谱内容或切换版本。
            {panel.first && "首次应用会建立覆盖全曲的 main 乐段。"}
          </small>
        </>
      )}
      {failure && <div role="alert">{failure}</div>}
    </>
  );
}
