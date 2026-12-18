import {
  useLayoutEffect,
  useRef,
  useState,
  type Dispatch,
  type SetStateAction,
} from "react";
import type { Task } from "../shared/types";
import { call, type Run } from "./api";
import { Dialog } from "./components";
import { TaskScoreComparison } from "./music/TaskScoreComparison";
import { comparisons } from "./music/task-comparison";
import { SupplementWithdrawal } from "./SupplementWithdrawal";
import {
  matchesTaskRollback,
  prepareTaskRollback,
} from "./task-rollback-intent";

export function TaskConversationTabs({
  task,
  run,
  open,
  tab,
  setTab,
  busy,
  pending,
  restartContext,
}: {
  task: Task;
  run: Run;
  open: (id: string) => void;
  tab: string;
  setTab: (tab: string) => void;
  busy: boolean;
  pending: boolean;
  restartContext: () => void;
}) {
  return (
    <nav className="conversation-tabs" aria-label="任务视图">
      {task.parentTaskId && (
        <button onClick={() => open(task.parentTaskId!)}>原任务</button>
      )}
      {[
        "对话",
        "资料与素材",
        "子任务",
        "文件",
        "要求",
        "执行记录",
        "决策记录",
      ].map((name) => (
        <button
          key={name}
          aria-pressed={tab === name}
          onClick={() => setTab(name)}
        >
          {name}
        </button>
      ))}
      <span />
      <SupplementWithdrawal task={task} run={run} />
      {["running", "queued", "waitingChildren"].includes(task.status) && (
        <button
          onClick={() =>
            void run(() => call("task.interrupt", { id: task.id }))
          }
        >
          中止
        </button>
      )}
      {!task.supplementWithdrawal &&
        (["interrupted", "failed"].includes(task.status) ||
          task.status === "waitingChildren") && (
          <button
            onClick={() =>
              void run(() => call("task.continue", { id: task.id, text: "" }))
            }
          >
            {task.status === "waitingChildren" ? "继续子任务" : "继续任务"}
          </button>
        )}
      {typeof window !== "undefined" &&
        "__TAURI__" in window &&
        task.threadId &&
        ["interrupted", "failed"].includes(task.status) && (
          <button
            disabled={busy || !!pending}
            title="保留工作副本、原会话历史和回退基线，用新 AI 会话检查已有进度后继续。"
            onClick={restartContext}
          >
            用新会话继续
          </button>
        )}
      <button
        disabled={task.workspacePrepared === false}
        title={
          task.workspacePrepared === false
            ? "前置子任务获批后创建工作副本"
            : undefined
        }
        onClick={() => void run(() => call("task.reveal", { id: task.id }))}
      >
        工作副本
      </button>
      {task.status === "completed" && (
        <button
          disabled={task.accepted}
          onClick={() => void run(() => call("task.accept", { id: task.id }))}
        >
          {task.accepted
            ? task.approvalSource === "automatic"
              ? "已自动审批"
              : "已认可"
            : "认可结果"}
        </button>
      )}
    </nav>
  );
}

export function TaskConversationFiles({
  task,
  paneVisible = true,
  keep,
  setKeep,
  currentFilePage,
  fileCount,
  setFilePage,
  setRollback,
}: {
  task: Pick<Task, "id" | "projectId" | "status" | "changes" | "conflicts">;
  paneVisible?: boolean;
  keep: string[];
  setKeep: Dispatch<SetStateAction<string[]>>;
  currentFilePage: number;
  fileCount: number;
  setFilePage: (page: number) => void;
  setRollback: (value: boolean) => void;
}) {
  const currentPaths = new Set(task.changes.map((change) => change.path));
  const missingKeep = keep.filter((path) => !currentPaths.has(path));
  const page = task.changes.slice(
    currentFilePage * 5,
    (currentFilePage + 1) * 5,
  );
  const scores =
    paneVisible && typeof window !== "undefined" && window.beaver?.music
      ? comparisons(task, page)
      : [];
  return (
    <div className="conversation-files">
      {page.map((change) => (
        <label key={change.path} title={change.path}>
          <input
            type="checkbox"
            checked={keep.includes(change.path)}
            onChange={(e) =>
              setKeep((old) =>
                e.target.checked
                  ? [...old, change.path]
                  : old.filter((p) => p !== change.path),
              )
            }
          />
          <span>{change.path}</span>
          <small>
            {task.conflicts.includes(change.path)
              ? "冲突"
              : !change.before
                ? "新增"
                : !change.after
                  ? "删除"
                  : "修改"}
          </small>
        </label>
      ))}
      {scores.length > 0 && (
        <TaskScoreComparison
          key={JSON.stringify([task.status, scores])}
          items={scores}
        />
      )}
      {missingKeep.length > 0 && (
        <p role="status">
          有 {missingKeep.length}{" "}
          个已选保留文件不再属于当前变更。核对后请更新保留选择。
          <button
            type="button"
            onClick={() =>
              setKeep((old) => old.filter((path) => currentPaths.has(path)))
            }
          >
            移除失效的保留选择
          </button>
        </p>
      )}
      <footer className="page-controls">
        <button
          disabled={!currentFilePage}
          onClick={() => setFilePage(currentFilePage - 1)}
        >
          ‹
        </button>
        <span>
          {currentFilePage + 1} / {fileCount} · {task.changes.length} 个文件
        </span>
        <button
          disabled={currentFilePage + 1 >= fileCount}
          onClick={() => setFilePage(currentFilePage + 1)}
        >
          ›
        </button>
        {task.status === "completed" && (
          <button className="danger" onClick={() => setRollback(true)}>
            标准回退
          </button>
        )}
      </footer>
    </div>
  );
}

export function TaskRollbackDialog({
  task,
  keep,
  run,
  close,
}: {
  task: Task;
  keep: string[];
  run: Run;
  close: () => void;
}) {
  const [intent] = useState(() => prepareTaskRollback(task, keep));
  const matches = !!intent && matchesTaskRollback(intent, task, keep);
  const [expired, setExpired] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [attempted, setAttempted] = useState(false);
  const pending = useRef(false);
  const mounted = useRef(false);
  useLayoutEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useLayoutEffect(() => {
    if (!matches) setExpired(true);
  }, [matches]);
  const submit = () => {
    if (!intent || !matches || expired || pending.current) return;
    pending.current = true;
    setSubmitting(true);
    setAttempted(true);
    void run(async () => {
      await call("task.rollback", { id: intent.taskId, keep: intent.keep });
      if (mounted.current) close();
    }).finally(() => {
      pending.current = false;
      if (mounted.current) setSubmitting(false);
    });
  };
  return (
    <Dialog title="标准回退" close={close}>
      <p>
        撤销本次核对的 {intent?.changes.size ?? 0} 个文件中的修改，保留勾选的
        {intent?.keep.length ?? 0} 个文件。遇到后续修改冲突时停止，不强行覆盖。
      </p>
      {!!intent?.keep.length && (
        <details>
          <summary>核对本次保留的文件</summary>
          <ul aria-label="回退时保留的文件">
            {intent.keep.map((path) => (
              <li key={path}>{path}</li>
            ))}
          </ul>
        </details>
      )}
      {(!matches || expired) && (
        <p role="alert">
          {attempted
            ? "当前任务或文件范围已变化。请先核对已发出请求的结果，不要使用旧确认。"
            : "当前任务或文件范围已变化，未发送回退。请关闭后重新检查文件变更和保留选择。"}
        </p>
      )}
      {submitting && <p role="status">正在回退；关闭窗口后请求仍可能完成。</p>}
      <footer>
        <button onClick={close}>取消</button>
        <button
          className="danger"
          disabled={!matches || expired || submitting}
          onClick={submit}
        >
          确认回退
        </button>
      </footer>
    </Dialog>
  );
}
