import { createContext, useContext, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { call } from "../api";
import { Dialog } from "../components";
import { errorMessage } from "../notification-state";
import { stageTaskScore } from "../document-drafts";
import { MusicPreview } from "./MusicPreview";
import { TaskDrumMerge } from "./TaskDrumMerge";
import { readComparison, type Comparison } from "./task-comparison";

type Result = Awaited<ReturnType<typeof readComparison>>;

// Standalone task windows have no project document workspace to navigate to.
export const TaskScoreNavigation = createContext<{
  projectId: string;
  open: (path: string) => void;
} | null>(null);

function Review({ intent }: { intent: Comparison }) {
  const { id, projectId, path, before, after } = intent;
  const [result, setResult] = useState<Result>();
  const [error, setError] = useState("");
  const [draftError, setDraftError] = useState("");
  const [merging, setMerging] = useState(false);
  const navigation = useContext(TaskScoreNavigation);
  useEffect(() => {
    let active = true;
    void call("task.musicComparison", { id, path })
      .then((raw) =>
        readComparison({ id, projectId, path, before, after }, raw),
      )
      .then((pair) => {
        if (active) setResult(pair);
      })
      .catch((reason: unknown) => {
        if (active) setError(errorMessage(reason));
      });
    return () => {
      active = false;
    };
  }, [id, projectId, path, before, after]);
  if (error) return <p role="alert">{error}</p>;
  if (!result) return <p role="status">正在核对任务前后的乐谱…</p>;
  const { drums } = result;
  const canMerge =
    navigation?.projectId === projectId &&
    !!drums?.cells &&
    !!window.beaver.music?.edit;
  if (merging && canMerge)
    return (
      <TaskDrumMerge
        projectId={projectId}
        path={path}
        pair={result}
        open={navigation.open}
        back={() => setMerging(false)}
      />
    );
  const openDraft =
    navigation && navigation.projectId === projectId
      ? (version: "before" | "after") => {
          try {
            const text = version === "before" ? result.original : result.edited;
            navigation.open(
              stageTaskScore(
                localStorage,
                navigation.projectId,
                intent,
                version,
                text,
              ),
            );
          } catch (reason) {
            setDraftError("未能另建乐谱草稿：" + errorMessage(reason));
          }
        }
      : undefined;
  return (
    <>
      <p>任务快照 · 只读，不跟随当前项目或工作副本变动。</p>
      {openDraft && <p>另建草稿会转到资料页，不覆盖原谱。保存后才写入项目。</p>}
      {draftError && <p role="alert">{draftError}</p>}
      <p>
        {!drums
          ? "小节数不同或鼓点未直接写成 16 格，无法逐格核对。"
          : drums.cells
            ? "第 " +
              drums.bars.map(({ bar }) => bar + 1).join("、") +
              " 小节共改动 " +
              drums.cells +
              " 个鼓格。" +
              (drums.onlyDrums
                ? "除鼓点外，旋律和其余源码逐字节一致。"
                : "鼓点之外的源码也有差异，可能只是排版。")
            : "鼓点相同，变化在其他源码中。"}
      </p>
      {canMerge && (
        <div className="music-line">
          <button type="button" onClick={() => setMerging(true)}>
            挑选鼓点到当前稿
          </button>
          <small>保留后来修改的旋律和未选鼓格</small>
        </div>
      )}
      <MusicPreview
        text={result.edited}
        baseline={result.original}
        taskReview={{ drumBars: drums?.bars ?? [], openDraft }}
      />
    </>
  );
}

export function TaskScoreComparison({ items }: { items: Comparison[] }) {
  const [selected, select] = useState(0);
  const [open, show] = useState(false);
  const item = items[selected];
  if (!item) return null;
  return (
    <div className="music-line task-music-compare">
      {items.length > 1 && (
        <select
          aria-label="要对比的任务乐谱"
          value={selected}
          onChange={(e) => select(Number(e.target.value))}
        >
          {items.map(({ path }, i) => (
            <option key={path} value={i}>
              {path}
            </option>
          ))}
        </select>
      )}
      <button type="button" onClick={() => show(true)}>
        对比乐谱改动
      </button>
      {open &&
        createPortal(
          <Dialog title="对比乐谱改动" close={() => show(false)}>
            <p style={{ overflowWrap: "anywhere" }}>{item.path}</p>
            <Review key={JSON.stringify(item)} intent={item} />
          </Dialog>,
          document.body,
        )}
    </div>
  );
}
