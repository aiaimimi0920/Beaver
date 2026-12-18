import { useState } from "react";
import {
  editInstrument,
  instrumentPanel,
  type InstrumentChange,
} from "./instrument-edits";
import { useDraftEdit } from "./use-draft-edit";

type Props = {
  source: string;
  id: string;
  apply?: (text: string, selected: string) => void;
  solo?: (id: string) => void;
};

export function InstrumentControls({ source, id, apply, solo }: Props) {
  const [slot, choose] = useState("");
  const [name, rename] = useState("");
  const [to, assign] = useState("");
  const { failure, busy, submit } = useDraftEdit();
  const panel = instrumentPanel(source);
  if (!panel) return null;
  const edit = typeof window !== "undefined" && window.beaver?.music?.edit;
  const uses = panel.roles.filter((r) => r.voice === id);
  const full = panel.voices.length === 12;
  const others = panel.voices.filter((v) => v !== id);
  function run(action: InstrumentChange) {
    if (!edit || !apply) return;
    void submit(
      () => editInstrument(source, id, action, edit),
      ({ text, selected }) => apply(text, selected),
    );
  }
  return (
    <>
      <div className="music-line">
        {solo && edit && (
          <button disabled={busy || panel.muted} onClick={() => solo(id)}>
            单独试听 {id}
          </button>
        )}
        <span>
          {uses.length
            ? uses.map((r) => r.label).join("、")
            : "备用乐器 · 尚未使用"}
        </span>
        {uses.length > 1 && <small>共用音色，调参会同时改变这些声音。</small>}
      </div>
      {solo && edit && (
        <small>
          {panel.muted
            ? "音效组已静音，调高音效音量后可单独试听。"
            : "单独试听使用所选小节的和弦和拾取音型，不改变乐谱。"}
        </small>
      )}
      {apply && edit && (
        <>
          <div className="music-line">
            {uses.length > 0 && (
              <label>
                乐器用途{" "}
                <select
                  value={slot}
                  disabled={busy}
                  onChange={(e) => choose(e.target.value)}
                >
                  <option value="">仅复制备用</option>
                  {uses.map((r) => (
                    <option key={r.slot} value={r.slot}>
                      {r.label}
                    </option>
                  ))}
                </select>
              </label>
            )}
            {!full ? (
              <>
                <label>
                  新乐器名{" "}
                  <input
                    maxLength={24}
                    placeholder="例如 foot"
                    value={name}
                    disabled={busy}
                    onChange={(e) => rename(e.target.value)}
                  />
                </label>
                <button
                  disabled={busy || !name}
                  onClick={() => run({ clone: name, slot: slot || undefined })}
                >
                  {slot ? "复制并分离" : "复制为备用乐器"}
                </button>
              </>
            ) : (
              <small>已达 12 件乐器上限，可改派或移除备用乐器。</small>
            )}
            {!uses.length && (
              <button disabled={busy} onClick={() => run({ remove: true })}>
                移除乐器 {id}
              </button>
            )}
          </div>
          {slot && others.length > 0 && (
            <div className="music-line">
              <label>
                改用现有乐器{" "}
                <select
                  value={to}
                  disabled={busy}
                  onChange={(e) => assign(e.target.value)}
                >
                  <option value="">选择乐器</option>
                  {others.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <button disabled={busy || !to} onClick={() => run({ slot, to })}>
                只改派此用途
              </button>
            </div>
          )}
          {failure && <div role="alert">{failure}</div>}
        </>
      )}
    </>
  );
}
