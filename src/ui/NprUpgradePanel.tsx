import { useLayoutEffect, useRef, useState } from "react";
import { call, type Run } from "./api";
import {
  matchesNprInspectionTarget,
  matchesNprReviewReceipt,
  nprUpgradeReview,
  type NprReviewInspection,
} from "./npr-upgrade-review-state";

interface Inspection extends NprReviewInspection {
  sourceCommit: string;
  targetCommit: string;
  changedFiles: string[];
  eligible: boolean;
}
const emptyDraft = { reason: "", acceptance: "" };

export function NprUpgradePanel({ id, run }: { id: string; run: Run }) {
  const [taskId, setTaskId] = useState("");
  const [lastInspection, setInspection] = useState<Inspection>();
  const [busy, setBusy] = useState(false);
  const pending = useRef<symbol | null>(null);
  const [draft, setDraft] = useState<{
    key: string;
    reason: string;
    acceptance: string;
  }>();
  const target = { id, ...(taskId.trim() ? { taskId: taskId.trim() } : {}) };
  const inspection = matchesNprInspectionTarget(lastInspection, target)
    ? lastInspection
    : undefined;
  const review = nprUpgradeReview(inspection, target);
  const reviewDraft =
    review.kind === "editable" && draft?.key === review.key
      ? draft
      : emptyDraft;

  useLayoutEffect(() => {
    setBusy(false);
    return () => {
      pending.current = null;
    };
  }, [id]);
  const execute = (work: (current: () => boolean) => Promise<void>) => {
    if (pending.current) return;
    const turn = Symbol();
    pending.current = turn;
    const current = () => pending.current === turn;
    setBusy(true);
    void run(async () => {
      try {
        await work(current);
      } catch (error: unknown) {
        if (current()) throw error;
      }
    }).finally(() => {
      if (current()) {
        pending.current = null;
        setBusy(false);
      }
    });
  };
  const clearInspection = () => setInspection(undefined);
  const inspect = async (current: () => boolean) => {
    clearInspection();
    const next = await call<Inspection>("project.npr.inspectUpgrade", target);
    if (!current()) return;
    if (
      !matchesNprInspectionTarget(next, target) ||
      !Array.isArray(next.changedFiles) ||
      !Array.isArray(next.blockers)
    )
      throw Error("依赖检查回执与当前目标不一致，或缺少检查结果。请重新检查。");
    setInspection(next);
  };
  const result = inspection?.latestOperation;
  const operationId = result?.operationId;
  return (
    <details>
      <summary>升级 / 回退 NPR 依赖</summary>
      <p>
        先停止项目任务和预览。升级会核验旧文件并保留备份，定制文件冲突时停止。
      </p>
      <label className="field">
        <span>任务 ID（留空升级项目根目录；任务工作副本需分别升级）</span>
        <input
          value={taskId}
          disabled={busy}
          onChange={(event) => {
            setTaskId(event.target.value);
            clearInspection();
          }}
        />
      </label>
      <button disabled={busy} onClick={() => execute(inspect)}>
        检查依赖升级
      </button>
      {busy && !inspection && <p role="status">正在核对依赖与复审状态…</p>}
      {inspection && (
        <>
          <p>目标：{inspection.target.path}</p>
          <p>
            {inspection.sourceCommit} → {inspection.targetCommit}
          </p>
          <p>
            变更文件：{inspection.changedFiles.length}；原计划和已验收版本保留。
          </p>
          {inspection.alreadyCurrent && (
            <p>当前 NPR 依赖已完整核验，无需升级。</p>
          )}
          {inspection.blockers.map((blocker) => (
            <p role="alert" key={blocker}>
              {blocker}
            </p>
          ))}
          {inspection.reviewRequired && (
            <p>任务冻结的 NPR 版本需要单独复审；升级不会自动继续任务。</p>
          )}
          <button
            disabled={busy || !inspection.eligible}
            onClick={() => {
              if (
                !window.confirm(
                  "为所选目标升级已核验的 NPR 依赖并保留回退备份？",
                )
              )
                return;
              execute(async (current) => {
                clearInspection();
                await call("project.npr.upgrade", {
                  ...target,
                  expectedOldCommit: inspection.sourceCommit,
                  expectedRuntimeSha256: inspection.runtimeSha256,
                });
                if (current()) await inspect(current);
              });
            }}
          >
            升级所选目标
          </button>
        </>
      )}
      {result && (
        <p>
          操作：{result.operationId}；状态：{result.status}
        </p>
      )}
      {operationId && (
        <button
          disabled={busy}
          onClick={() => {
            if (
              !window.confirm(
                "恢复该次升级的原依赖和运行时？后续定制改动会阻止回退。",
              )
            )
              return;
            execute(async (current) => {
              clearInspection();
              await call("project.npr.rollbackUpgrade", { id, operationId });
              if (current()) await inspect(current);
            });
          }}
        >
          回退该次依赖升级
        </button>
      )}
      {review.kind === "verified" && (
        <p role="status">
          此任务的 NPR 依赖复审已核验；继续执行须在任务面板单独确认。
        </p>
      )}
      {review.kind === "blocked" && (
        <p role="status">先完成并核验该任务副本的依赖升级，再提交复审。</p>
      )}
      {review.kind === "editable" && inspection && (
        <>
          <p>
            依赖复审保留原计划，仅记录本次升级后的执行版本。请核对新依赖和原验收范围。
          </p>
          <pre>{JSON.stringify(review.request.reviewedWorkflow, null, 2)}</pre>
          <label className="field">
            <span>复审理由</span>
            <textarea
              value={reviewDraft.reason}
              disabled={busy}
              onChange={(event) =>
                setDraft({
                  ...reviewDraft,
                  key: review.key,
                  reason: event.target.value,
                })
              }
            />
          </label>
          <label className="field">
            <span>继续执行时保持的验收范围</span>
            <textarea
              value={reviewDraft.acceptance}
              disabled={busy}
              onChange={(event) =>
                setDraft({
                  ...reviewDraft,
                  key: review.key,
                  acceptance: event.target.value,
                })
              }
            />
          </label>
          <button
            disabled={
              busy ||
              !reviewDraft.reason.trim() ||
              !reviewDraft.acceptance.trim()
            }
            onClick={() =>
              execute(async (current) => {
                clearInspection();
                try {
                  const receipt = await call("project.npr.reviewUpgrade", {
                    ...review.request,
                    reviewReason: reviewDraft.reason.trim(),
                    acceptance: reviewDraft.acceptance.trim(),
                  });
                  if (!current()) return;
                  if (!matchesNprReviewReceipt(receipt, review.request))
                    throw Error("返回的复审身份或运行时不一致");
                  setInspection({
                    ...inspection,
                    reviewRequired: false,
                    reviewSatisfied: true,
                  });
                } catch (error: unknown) {
                  throw Error(
                    `复审回执尚未确认，请重新检查，再决定是否重试：${error instanceof Error ? error.message : String(error)}`,
                  );
                }
              })
            }
          >
            确认依赖复审（不自动继续）
          </button>
        </>
      )}
    </details>
  );
}
