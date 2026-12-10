import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import type { AssetTaskState } from "../../shared/asset-task";
import type {
  DeliveryDecision,
  DeliveryState,
} from "../../shared/asset-delivery";
import type { TaskStatus } from "../../shared/types";
import { call, type Run } from "../api";
import { errorMessage } from "../notification-state";
import { DeliveryFiles } from "./DeliveryFiles";
import { WorkPanel } from "./WorkPanel";
import { FrameworkPanel } from "./FrameworkPanel";
import {
  deliveryReviewTarget,
  sameDeliveryScope,
  type DeliveryReviewDraft,
} from "./delivery-review-draft";
import { stageDeliveryPresentation } from "./asset-delivery-presentation";
import "./asset-delivery.css";

export function DeliveryPanel({
  id,
  projectId,
  review,
  asset,
  status,
  run,
}: {
  id: string;
  projectId: string;
  review: DeliveryReviewDraft;
  asset: AssetTaskState;
  status: TaskStatus;
  run: Run;
}) {
  const [data, setData] = useState<DeliveryState | null>(null);
  const [readAttempt, retryRead] = useState(0);
  const [error, setError] = useState("");
  const draftState = useSyncExternalStore(
    review.subscribe,
    review.getSnapshot,
    review.getSnapshot,
  );
  const busy = !!draftState.active;
  const scope = { projectId, taskId: id };
  const mounted = useRef(false);
  const sequence = useRef(0);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect(() => {
    let disposed = false;
    const read = ++sequence.current;
    call<DeliveryState>("assetTask.deliveryState", { id })
      .then((next) => {
        if (!disposed && read === sequence.current) {
          setData(next);
          setError("");
        }
      })
      .catch((failure: unknown) => {
        if (!disposed && read === sequence.current)
          setError(errorMessage(failure));
      });
    return () => {
      disposed = true;
    };
  }, [id, asset.revision, readAttempt]);
  if (!asset.delivery)
    return (
      <section>
        <p>
          此任务尚未启用分阶段审批。需要逐步交付时，请在制作前让 Codex 用
          beaver_task 的 deliveryPlan 定义阶段。
        </p>
        <FrameworkPanel
          key={id}
          id={id}
          status={status}
          work={asset.work}
          run={run}
        />
      </section>
    );
  if (!data || error)
    return (
      <section>
        <p role={error ? "alert" : "status"}>{error || "正在读取候选版本…"}</p>
        {error && (
          <button type="button" onClick={() => retryRead((old) => old + 1)}>
            重试读取候选记录
          </button>
        )}
      </section>
    );
  const flow = data.workflow;
  const ownDraft =
    draftState.draft && sameDeliveryScope(draftState.draft.target.scope, scope)
      ? draftState.draft
      : null;
  const explicitSelection =
    draftState.selected && sameDeliveryScope(draftState.selected.scope, scope)
      ? draftState.selected.candidateId
      : undefined;
  const selected = explicitSelection ?? ownDraft?.target.candidateId;
  const candidates = data.candidates.filter((item) => item.taskId === id);
  const candidate =
    candidates.find((item) => item.id === selected) ?? candidates[0];
  const presentation = stageDeliveryPresentation(asset, data, status);
  const pending = !!candidate && flow?.pending === candidate.id;
  const reopen =
    candidate && !flow?.pending && flow?.approved.includes(candidate.id);
  const target =
    candidate && (pending || reopen)
      ? deliveryReviewTarget(scope, candidate, pending ? "pending" : "approved")
      : null;
  const note = review.note(target);
  const otherDraft =
    draftState.draft && draftState.draft.target.key !== target?.key
      ? draftState.draft
      : null;
  const mayReview =
    !!target &&
    ["awaitingInput", "interrupted", "failed"].includes(status) &&
    data.revision === asset.revision &&
    review.maySend(scope, data.revision);
  const decide = (decision: DeliveryDecision) => {
    if (!target || !mayReview) return;
    const intent = review.begin(target, data.revision, decision);
    if (!intent) return;
    sequence.current += 1;
    void run(
      async () => {
        const receipt = await call("assetTask.deliveryDecide", intent.payload);
        if (!review.confirm(intent, receipt))
          throw new Error("无法核对审批回执，原意见保留，可手动重试。");
        if (!mounted.current) return;
        const read = ++sequence.current;
        const next = await call<DeliveryState>("assetTask.deliveryState", {
          id,
        });
        if (mounted.current && read === sequence.current) {
          setData(next);
          setError("");
        }
      },
      decision === "approve"
        ? "已批准，任务将继续"
        : "已登记修改要求，任务将继续",
    ).finally(() => review.finish(intent));
  };
  return (
    <section className="delivery-panel">
      <h2>阶段交付</h2>
      {presentation.current && (
        <p>
          {flow?.templateId} · 模板版本 {flow?.templateVersion} · 已批准{" "}
          {flow?.approved.length} / {asset.stages.length}
        </p>
      )}
      <p role="status">{presentation.label}</p>
      {busy && <p role="status">正在确认审批结果，暂不能重复提交。</p>}
      {otherDraft && (
        <section className="asset-notice" aria-label="保留的未提交意见">
          <p>
            {ownDraft
              ? `候选 ${ownDraft.target.candidateId} 的未提交意见仍保留，不会附到当前审批。`
              : "此窗口保留了其他项目或任务的未提交意见，不会附到当前审批。"}
          </p>
          {ownDraft && (
            <textarea
              aria-label="保留的原候选意见"
              value={ownDraft.text}
              readOnly
            />
          )}
          {ownDraft &&
            ownDraft.target.candidateId !== candidate?.id &&
            candidates.some(
              (item) => item.id === ownDraft.target.candidateId,
            ) && (
              <button
                type="button"
                disabled={busy}
                onClick={() =>
                  review.select(scope, ownDraft.target.candidateId)
                }
              >
                查看原候选
              </button>
            )}
          <button
            type="button"
            disabled={busy}
            onClick={() => review.discard(otherDraft)}
          >
            丢弃保留的草稿
          </button>
        </section>
      )}
      <WorkPanel work={data.work} currentStage={presentation.stage?.id} />
      {candidate ? (
        <>
          <label>
            候选历史
            <select
              value={candidate.id}
              disabled={busy}
              onChange={(event) => review.select(scope, event.target.value)}
            >
              {candidates.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.stageId} ·{" "}
                  {!presentation.current
                    ? "历史快照"
                    : flow?.pending === item.id
                      ? "待审批"
                      : flow?.approved.includes(item.id)
                        ? "已批准"
                        : "历史版本"}{" "}
                  · {item.createdAt} · {item.id.slice(0, 8)}
                </option>
              ))}
            </select>
          </label>
          <p>{candidate.summary}</p>
          <details>
            <summary>输入与执行身份</summary>
            <p>
              输入候选：{candidate.inputCandidates.join(", ") || "无上游候选"}
            </p>
            <p>候选：{candidate.id}</p>
            <p>阶段：{candidate.stageId}</p>
            <p>
              绑定的执行尝试：
              {candidate.attemptIds?.join(", ") || "未登记子任务"}
            </p>
            <p>
              Thread：{candidate.threadId} / Turn：{candidate.turnId}
            </p>
            <p>Blender 会话：{candidate.sessionId || "未记录"}</p>
          </details>
          <DeliveryFiles
            key={candidate.id}
            projectId={projectId}
            candidate={candidate}
            run={run}
          />
          {target && (
            <>
              <label>
                修改意见
                <textarea
                  value={note}
                  disabled={busy || !!otherDraft}
                  maxLength={4000}
                  onChange={(event) => review.edit(target, event.target.value)}
                  placeholder="退回或返工时必须填写"
                />
              </label>
              <div className="asset-toolbar">
                {pending && (
                  <>
                    <button
                      disabled={!mayReview}
                      onClick={() => decide("approve")}
                    >
                      批准并继续
                    </button>
                    <button
                      disabled={!mayReview || !note.trim()}
                      onClick={() => decide("reject")}
                    >
                      退回修改
                    </button>
                  </>
                )}
                {reopen && (
                  <button
                    disabled={!mayReview || !note.trim()}
                    onClick={() => decide("reopen")}
                  >
                    从此阶段返工
                  </button>
                )}
              </div>
              <p>
                批准会核验文件哈希并继续任务。返工会使后续阶段的批准失效，旧候选仍保留；执行中请先中止任务。
              </p>
            </>
          )}
          {data.decisions
            .filter((record) => record.request.candidateId === candidate.id)
            .map((record, index) => (
              <p key={index}>
                用户决定：{record.request.decision} · {record.time}
                <br />
                {record.request.note}
              </p>
            ))}
        </>
      ) : (
        <p>
          {presentation.current
            ? "等待 Codex 提交本阶段的实际文件。"
            : "没有可浏览的历史候选。"}
        </p>
      )}
      <FrameworkPanel
        key={id}
        id={id}
        status={status}
        candidate={candidate}
        work={data.work}
        run={run}
      />
    </section>
  );
}
