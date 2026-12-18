import { useState } from "react";
import { useDraftEdit } from "./use-draft-edit";
import { cueLinks, cuePanel, editCue, type CueChange } from "./cue-edits";
import { surfaces, timing, type Cue } from "./performance-controls";
import { CueSoundFields } from "./CueSoundFields";

export type CueAudition = {
  stop: () => void;
  play: (cue: Cue, adding: boolean) => void;
};

type Props = {
  source: string;
  change: (text: string) => void;
  audition?: CueAudition;
};
type Panel = NonNullable<ReturnType<typeof cuePanel>>;

export function CueControls(props: Props) {
  const panel = cuePanel(props.source);
  if (!panel || !window.beaver.music?.edit) return null;
  return (
    <details className="music-studio">
      <summary>音效设计 · {panel.cues.length} / 8</summary>
      <CueList key={props.source} {...props} panel={panel} />
      <small>
        应用后点「试听」，再点上方音效名。请用连续试听，不要勾选循环本小节。
        保存后才写入项目；游戏仍需调用 trigger 或 dispatch。
      </small>
    </details>
  );
}

function CueList({ panel, ...props }: Props & { panel: Panel }) {
  const [index, select] = useState<number>();
  if (index !== undefined)
    return (
      <CueForm
        {...props}
        panel={panel}
        initial={panel.cues[index]}
        cancel={() => select(undefined)}
      />
    );
  return (
    <>
      {panel.cues.map((item, i) => (
        <div key={item.event} className="music-line">
          <strong>{item.event}</strong>
          <span>
            {"impact" in item
              ? surfaces[item.impact] + " · " + item.hz + " Hz"
              : item.voice + " · " + item.gap + " ms"}{" "}
            · {timing[item.grid]} · {item.level}%
          </span>
          <button onClick={() => select(i)}>编辑音效 {item.event}</button>
        </div>
      ))}
      {panel.cues.length < 8 && (
        <button onClick={() => select(panel.cues.length)}>添加音效</button>
      )}
    </>
  );
}

function CueForm({
  panel,
  source,
  change,
  initial,
  audition,
  cancel,
}: Props & {
  panel: Panel;
  initial?: Cue;
  cancel: () => void;
}) {
  const [value, update] = useState<Cue>(
    initial ?? {
      event: "",
      voice: panel.pickup,
      grid: "now",
      degrees: [0, 2, 1],
      register: 1,
      gap: 35,
      level: 68,
    },
  );
  const [signal, bind] = useState("");
  const { failure, busy, submit } = useDraftEdit();
  const refs = cueLinks(panel.bindings, value.event);
  function set(next: Cue) {
    audition?.stop();
    update(next);
  }
  function apply(op: CueChange) {
    audition?.stop();
    return submit(() => editCue(source, op, window.beaver.music!.edit), change);
  }
  return (
    <>
      {panel.first && (
        <small>首次添加会创建覆盖全曲的 main 乐段，不添加伴奏轨。</small>
      )}
      <div className="music-line">
        <label>
          音效名{" "}
          <input
            value={value.event}
            maxLength={24}
            disabled={busy || !!initial}
            placeholder="例如 spark"
            onChange={(e) => set({ ...value, event: e.target.value })}
          />
        </label>
        {!initial && (
          <label>
            同时绑定游戏信号{" "}
            <input
              value={signal}
              maxLength={24}
              disabled={busy || panel.bindings.length === 16}
              placeholder={
                panel.bindings.length === 16 ? "绑定已满" : "可选，例如 reward"
              }
              onChange={(e) => bind(e.target.value)}
            />
          </label>
        )}
      </div>
      <div className="music-line">
        <label>
          音效起音{" "}
          <select
            value={value.grid}
            disabled={busy}
            onChange={(e) =>
              set({ ...value, grid: e.target.value as Cue["grid"] })
            }
          >
            {Object.entries(timing).map(([grid, label]) => (
              <option key={grid} value={grid}>
                {label}
              </option>
            ))}
          </select>
        </label>
      </div>
      <CueSoundFields
        value={value}
        set={set}
        disabled={busy}
        voices={panel.voices}
        pickup={panel.pickup}
      />
      {audition && (
        <div className="music-line">
          <button
            disabled={busy || !value.event}
            onClick={() => audition.play(value, !initial)}
          >
            单独预听音效
          </button>
          <small>
            按所选小节开头试听一次，不改草稿。合拍和配乐避让请在应用后复听质检。
          </small>
        </div>
      )}
      {initial && refs.names.length > 0 && (
        <small>
          {refs.names.join("、")}{" "}
          正在使用此音效。改音色保留绑定；移除前请核对信号。
        </small>
      )}
      <div className="music-line">
        <button
          disabled={busy}
          onClick={() =>
            void apply(initial ? { update: value } : { add: value, signal })
          }
        >
          应用音效到草稿
        </button>
        <button
          onClick={() => {
            audition?.stop();
            cancel();
          }}
        >
          取消
        </button>
        {initial && !refs.names.length && (
          <button
            disabled={busy}
            onClick={() => void apply({ remove: initial.event, signals: [] })}
          >
            移除音效 {initial.event}
          </button>
        )}
        {initial && refs.simple && !!refs.names.length && (
          <button
            disabled={busy}
            onClick={() =>
              void apply({ remove: initial.event, signals: refs.names })
            }
          >
            同时移除 {initial.event} 和绑定 {refs.names.join("、")}
          </button>
        )}
      </div>
      {failure && <div role="alert">{failure}</div>}
    </>
  );
}
