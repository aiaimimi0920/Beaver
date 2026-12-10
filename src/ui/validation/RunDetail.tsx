import { memo, useMemo, useState, useSyncExternalStore } from "react";
import type { SourceReference } from "./flow";
import type { Task } from "../../shared/types";
import { Icon } from "../Icon";
import { CodeResults } from "./CodeResults";
import {
  ConfirmEvidence,
  evidenceConfirmationScope,
  planEvidenceConfirmation,
  type EvidenceConfirmationIntent,
} from "./ConfirmEvidence";
import { EvidenceViewer } from "./EvidenceViewer";
import { isReadableEvidence, type SelectedEvidenceRead } from "./EvidenceMedia";
import { FeedbackPanel } from "./FeedbackPanel";
import {
  bindFeedbackSelection,
  feedbackDraftScope,
  matchingFeedbackSelection,
  type BoundFeedbackSelection,
  type ValidationFeedbackDrafts,
} from "./feedback-review-drafts";
import { SourcePanel } from "./SourcePanel";
import { validationSourceReferences } from "./validation-source-references";
import {
  label,
  running,
  shortId,
  time,
  tone,
  verdictLabel,
  type Feedback,
  type Mutate,
  type Selection,
  type ValidationRun,
} from "./types";
import { perform, useValidationQuery } from "./useValidation";
import { canRerunValidationHistory } from "./validation-workbench-target";

export function RunDetail({
  projectId,
  runId,
  active = true,
  tasks,
  feedback,
  feedbackDrafts,
  mutate,
  busy,
  openRun,
  openTask,
}: {
  projectId: string;
  runId: string;
  active?: boolean;
  tasks: Task[];
  feedback: Feedback[];
  feedbackDrafts: ValidationFeedbackDrafts;
  mutate: Mutate;
  busy: boolean;
  openRun: (id: string) => void;
  openTask: (id: string) => void;
}) {
  const {
    data: reported,
    error,
    refresh,
  } = useValidationQuery<ValidationRun>(
    "validation.run.get",
    { projectId, runId },
    running,
  );
  const [selection, setSelection] = useState<{
    scope: string;
    attachment: BoundFeedbackSelection;
  }>();
  const [confirmation, setConfirmation] =
    useState<EvidenceConfirmationIntent>();
  const [panel, setPanel] = useState("results");
  const [viewedMedia, setViewedMedia] = useState<SelectedEvidenceRead>();
  const run =
    reported?.id === runId && reported.projectId === projectId
      ? reported
      : undefined;
  const scope = run ? feedbackDraftScope(run) : "";
  const confirmable = useMemo(
    () => run && evidenceConfirmationScope(run),
    [run],
  );
  // Text changes update the form but do not rerender the evidence viewers.
  const draftAttachment = useSyncExternalStore(
    feedbackDrafts.subscribe,
    () => feedbackDrafts.get(scope)?.attachment,
    () => undefined,
  );
  if (!run)
    return (
      <p className={error || reported ? "validation-error" : "muted"}>
        {error ??
          (reported ? "运行回执与当前项目或记录不一致。" : "正在读取运行…")}
        <button onClick={refresh}>刷新</button>
      </p>
    );
  const rerunAvailable = canRerunValidationHistory(projectId, run);
  const first = run.evidence[0];
  const savedAttachment =
    selection?.scope === scope ? selection.attachment : draftAttachment;
  const selectedFromAttachment = savedAttachment
    ? matchingFeedbackSelection(run, savedAttachment)
    : undefined;
  const selected: Selection = savedAttachment
    ? (selectedFromAttachment ?? {})
    : {
        evidenceId: first?.id,
        ...(first?.kind === "video"
          ? { range: [first.start, first.end] as [number, number] }
          : {}),
      };
  const attachment = savedAttachment ?? bindFeedbackSelection(run, selected);
  const staleAttachment = selectedFromAttachment === null;
  const change = (value: Selection) => {
    const next = bindFeedbackSelection(run, value);
    setSelection({ scope, attachment: next });
    feedbackDrafts.changeAttachment(scope, next);
  };
  const media = run.evidence.find((e) => e.id === selected.evidenceId);
  const reviewIntent =
    active && isReadableEvidence(run, media, viewedMedia)
      ? planEvidenceConfirmation(confirmable, media?.id)
      : undefined;
  const approved = new Set(
    run.confirmations
      .filter((c) => c.source === "user")
      .flatMap((c) => c.evidenceIds),
  );
  return (
    <article className="validation-run-detail">
      <header>
        <h2>本次结果</h2>
        <span className={`validation-status validation-${tone(run)}`}>
          {label(run.status)} · {verdictLabel(run)}
        </span>
      </header>
      <p className="muted">
        运行 {shortId(run.id)} · {time(run.createdAt)} · 快照{" "}
        <code title={run.snapshotId}>{shortId(run.snapshotId)}</code>
        {run.flow && ` · 流程 v${run.flow.revision}`}
        {run.releaseId && " · 正式发布候选"}
      </p>
      {running(run) && (
        <div className="validation-progress" role="status">
          <span>
            {label(run.phase)}
            {run.flow
              ? ` · ${run.completedSteps}/${run.flow.definition.steps.length} 步`
              : " · 忙碌中"}
          </span>
          <progress
            max={run.flow?.definition.steps.length ?? 1}
            value={
              run.flow && run.completedSteps ? run.completedSteps : undefined
            }
          />
        </div>
      )}
      <div className="validation-toolbar">
        <button
          disabled={busy || !rerunAvailable}
          onClick={() => {
            if (busy || !rerunAvailable) return;
            perform(
              mutate<{ runIds: string[] }>("validation.run.rerun", {
                runId: run.id,
              }).then((result) => {
                const firstRun = result.runIds[0];
                if (firstRun) openRun(firstRun);
              }),
            );
          }}
        >
          <Icon name="refresh" />
          重跑此记录的流程
        </button>
        {running(run) && (
          <button
            disabled={busy}
            onClick={() =>
              perform(
                run.managed
                  ? mutate("validation.run.cancel", { runId: run.id })
                  : mutate("task.interrupt", { id: run.taskId }),
              )
            }
          >
            停止本次运行
          </button>
        )}
        {run.taskId && (
          <button onClick={() => openTask(run.taskId!)}>关联任务</button>
        )}
        <button title="刷新结果" aria-label="刷新结果" onClick={refresh}>
          <Icon name="refresh" />
        </button>
      </div>
      {!rerunAvailable && (
        <p role="status">此记录没有可核对的原测试定义，不能重跑。</p>
      )}
      {error && <p className="validation-error">{error}</p>}
      {run.error && <p className="validation-error">{run.error}</p>}
      {run.integrityError && (
        <p className="validation-error">证据完整性异常：{run.integrityError}</p>
      )}
      <nav className="validation-result-nav" aria-label="运行结果内容">
        {(
          [
            ["results", run.kind === "code" ? "用例结果" : "画面证据"],
            ["feedback", "问题反馈"],
            ["source", "来源代码"],
            ["log", "运行日志"],
          ] as const
        ).map(([id, title]) => (
          <button
            key={id}
            className={panel === id ? "active" : ""}
            aria-pressed={panel === id}
            onClick={() => setPanel(id)}
          >
            {title}
            {id === "feedback" && selected.region && (
              <span
                className="validation-selection-dot"
                title="已附带框选区域"
              />
            )}
          </button>
        ))}
      </nav>
      <div className="validation-result-panel" hidden={panel !== "results"}>
        {run.kind === "code" ? (
          <CodeResults run={run} />
        ) : (
          <>
            <EvidenceViewer
              run={run}
              selection={selected}
              active={active && panel === "results"}
              change={change}
              onSelectedRead={setViewedMedia}
            />
            <div className="validation-toolbar">
              <button onClick={() => setPanel("feedback")}>
                <Icon name="tasks" />
                {selected.region ? "反馈选中区域" : "提交问题"}
              </button>
              <button
                className="primary"
                disabled={busy || !reviewIntent}
                onClick={() => {
                  if (!busy && reviewIntent) setConfirmation(reviewIntent);
                }}
              >
                标记画面正确
              </button>
              <span>
                用户已认可 {approved.size}/{run.evidence.length} 项
              </span>
              {run.kind === "visual" &&
                run.status === "completed" &&
                !run.integrityError &&
                run.evidence.length > 0 &&
                !reviewIntent && (
                  <span className="muted">
                    {confirmable
                      ? media
                        ? "当前画面尚不可查看。请等待读取、播放视频或重读此证据，再标记正确。"
                        : "请先选择并查看画面，再标记正确。"
                      : "画面回执不完整，请刷新结果后再确认。"}
                  </span>
                )}
            </div>
            {run.judgments.length > 0 && (
              <details>
                <summary>自动对比依据与差异</summary>
                <pre>{JSON.stringify(run.judgments, null, 2)}</pre>
              </details>
            )}
          </>
        )}
      </div>
      <div className="validation-result-panel" hidden={panel !== "source"}>
        <RunSources key={run.id} run={run} capture={media?.references} />
      </div>
      <div className="validation-result-panel" hidden={panel !== "feedback"}>
        <FeedbackPanel
          key={scope}
          run={run}
          selection={selected}
          attachment={attachment}
          staleAttachment={staleAttachment}
          drafts={feedbackDrafts}
          change={change}
          tasks={tasks}
          feedback={feedback}
          mutate={mutate}
          busy={busy}
          openTask={openTask}
          openRun={openRun}
        />
      </div>
      <div className="validation-result-panel" hidden={panel !== "log"}>
        <p>
          {run.engineVersion || "引擎尚未就绪"} · {run.runnerVersion}
        </p>
        <pre>{run.log || "暂无日志"}</pre>
      </div>
      {confirmation && (
        <ConfirmEvidence
          run={run}
          intent={confirmation}
          mutate={mutate}
          busy={busy}
          close={() => setConfirmation(undefined)}
          saved={refresh}
        />
      )}
    </article>
  );
}

const RunSources = memo(function RunSources({
  run,
  capture,
}: {
  run: ValidationRun;
  capture?: readonly SourceReference[];
}) {
  const flow = run.flow?.definition.references;
  const references = useMemo(
    () => validationSourceReferences(flow, capture),
    [flow, capture],
  );
  return <SourcePanel run={run} references={references} />;
});
