import { useLayoutEffect, useRef, useState } from "react";
import { call } from "../api";
import { scoreTarget, stageScoreEdit } from "../document-drafts";
import { errorMessage } from "../notification-state";
import { drumOptions, previewDrums, type ScorePair } from "./drum-merge";
import { MusicPreview } from "./MusicPreview";
import { drumNames } from "./score-grid";
import { readCurrentScore } from "./task-comparison";

type Props = {
  projectId: string;
  path: string;
  pair: ScorePair;
  open: (path: string) => void;
  back: () => void;
};

async function readDisk(id: string, path: string) {
  return readCurrentScore(path, await call("document.read", { id, path }));
}

async function load(id: string, path: string, pair: ScorePair) {
  const disk = await readDisk(id, path);
  const target = scoreTarget(localStorage, id, disk);
  return { target, options: drumOptions(pair, target.text) };
}

export function TaskDrumMerge({ projectId, path, pair, open, back }: Props) {
  const [work, setWork] = useState<Awaited<ReturnType<typeof load>>>();
  const [preview, show] = useState<Awaited<ReturnType<typeof previewDrums>>>();
  const [selected, select] = useState(new Set<number>());
  const [error, fail] = useState("");
  const [busy, setBusy] = useState(false);
  const session = useRef<AbortController | null>(null);
  useLayoutEffect(() => {
    const request = new AbortController();
    session.current = request;
    void load(projectId, path, pair).then(
      (data) => {
        if (!request.signal.aborted) setWork(data);
      },
      (reason) => {
        if (!request.signal.aborted) fail(errorMessage(reason));
      },
    );
    return () => request.abort();
  }, [projectId, path, pair]);

  async function confirm() {
    const active = session.current?.signal;
    if (!active || active.aborted || !work || busy) return;
    setBusy(true);
    fail("");
    try {
      if (!preview) {
        const next = await previewDrums(
          work.options,
          selected,
          window.beaver.music!.edit,
        );
        if (!active.aborted) show(next);
      } else {
        const disk = await readDisk(projectId, path);
        if (active.aborted) return;
        open(
          stageScoreEdit(
            localStorage,
            projectId,
            disk,
            work.target,
            preview.text,
          ),
        );
      }
    } catch (reason) {
      if (!active.aborted) fail(errorMessage(reason));
    } finally {
      if (!active.aborted) setBusy(false);
    }
  }

  function toggle(keys: number[]) {
    const next = new Set(selected);
    const remove = keys.every((key) => next.has(key));
    for (const key of keys) {
      if (remove) next.delete(key);
      else next.add(key);
    }
    select(next);
    fail("");
  }

  const options = work?.options;
  return (
    <div className="music-preview">
      <div className="music-line">
        <button type="button" onClick={back}>
          返回任务对比
        </button>
        {work &&
          (work.target.text === work.target.disk.text
            ? "当前稿：已保存版"
            : "当前稿：含本地未保存的编辑")}
      </div>
      {error && <div role="alert">无法采纳鼓点：{error}</div>}
      {!options && !error && <span role="status">正在核对当前乐谱…</span>}
      {work && options && (
        <>
          <div className="music-line">
            {preview ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => {
                  show(undefined);
                  fail("");
                }}
              >
                重选鼓格
              </button>
            ) : (
              <button
                type="button"
                disabled={busy || !options.available.length}
                onClick={() => toggle(options.available)}
              >
                {selected.size && selected.size === options.available.length
                  ? "清除选择"
                  : "全选可采纳鼓格"}
              </button>
            )}
            <button
              type="button"
              className="primary"
              disabled={busy || !selected.size}
              onClick={() => void confirm()}
            >
              {busy ? "正在核对…" : preview ? "应用到当前草稿" : "预览所选鼓点"}
            </button>
            <span role="status">
              已选 {selected.size} 格 · 可采纳 {options.available.length} 格 ·
              冲突 {options.conflicts} 格
            </span>
          </div>
          {preview ? (
            <>
              <small>
                仅应用所选鼓格并转到资料页，不重新合入任务。
                {preview.text === work.target.disk.text
                  ? "应用后与已保存版相同，将不再有未保存的编辑。"
                  : "点「保存」才会写入项目。"}
              </small>
              <MusicPreview
                text={preview.text}
                baseline={options.source}
                taskReview={{ merging: true, drumBars: preview.drumBars }}
              />
            </>
          ) : (
            <>
              <small>
                按小节编号对应，不追踪段内重排。只列出任务前 →
                任务后的鼓格变化，冲突和已包含的格保留当前值。
              </small>
              {options.rows.map(({ bar, section, cells }) => {
                const keys = cells.filter((c) => c.available).map((c) => c.key);
                return (
                  <div
                    key={bar}
                    className="drum-choice"
                    role="group"
                    aria-label={"第 " + (bar + 1) + " 小节"}
                  >
                    <div className="music-line">
                      <strong>
                        第 {bar + 1} 小节 · {section}
                      </strong>
                      <button
                        type="button"
                        disabled={busy || !keys.length}
                        onClick={() => toggle(keys)}
                      >
                        {keys.length && keys.every((key) => selected.has(key))
                          ? "取消本节"
                          : "全选本节"}
                      </button>
                    </div>
                    <div className="music-parameters">
                      {cells.map(
                        ({
                          key,
                          index,
                          before,
                          after,
                          hit,
                          available,
                          conflict,
                        }) => (
                          <label
                            key={key}
                            data-conflict={conflict || undefined}
                          >
                            <input
                              type="checkbox"
                              checked={selected.has(key)}
                              disabled={busy || !available}
                              onChange={() => toggle([key])}
                            />
                            第 {index + 1} 格 {drumNames[before]} →{" "}
                            {drumNames[after]}
                            {conflict
                              ? "（冲突，保留" + drumNames[hit] + "）"
                              : !available && "（已包含）"}
                          </label>
                        ),
                      )}
                    </div>
                  </div>
                );
              })}
            </>
          )}
        </>
      )}
    </div>
  );
}
