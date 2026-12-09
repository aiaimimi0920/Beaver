import { objectTaskPlanSchema } from "../../shared/object-tasks";
import type { ObjectTaskWorkspaceState } from "./object-task-workspace";

type ReadyState = Extract<ObjectTaskWorkspaceState, { kind: "ready" }>;

export type PlanningProposalSession = {
  input: {
    goal: string;
    acceptance: string;
    expectedDraftRevision: number;
    expectedPlanRevision: number;
  };
  proposal?: unknown;
  conflict?: string | null;
};

const granularityLabels = { coarse: "粗修", medium: "中修", fine: "精修" };
const sourceLabels = { user: "用户", codex: "Codex", automatic: "自动补充" };

function adoptionBlock(
  session: PlanningProposalSession,
  state: ReadyState,
  readable: boolean,
) {
  if (
    state.committedRequestId ||
    session.conflict === "OBJECT_TASK_DRAFT_LOCKED"
  )
    return "当前草稿已提交并锁定，这份提案不能采纳。";
  if (
    session.conflict ||
    session.input.expectedDraftRevision !== state.draftRevision ||
    session.input.expectedPlanRevision !== state.snapshot.planRevision ||
    session.input.expectedPlanRevision !== state.planRevision
  )
    return "提案所依据的草稿或计划版本已变化。请放弃这份提案，再基于当前版本重新规划。";
  if (state.conflict) return "草稿存在同步冲突。处理冲突前不能采纳这份提案。";
  if (state.dirty)
    return "当前有未保存的草稿修改，不会被提案覆盖。保存修改后，请基于新版本重新规划。";
  if (!readable) return "无法读取这份提案，不能在未审阅内容时采纳。";
  return null;
}

export function ObjectTaskPlanningProposal({
  session,
  state,
  submitting,
  onAdopt,
  onDiscard,
}: {
  session: PlanningProposalSession;
  state: ReadyState;
  submitting: boolean;
  onAdopt: () => void;
  onDiscard: () => void;
}) {
  const parsed = objectTaskPlanSchema.safeParse(session.proposal);
  const proposal =
    parsed.success && parsed.data.tasks.length ? parsed.data : null;
  const block = adoptionBlock(session, state, proposal !== null);
  const taskNames = new Map(
    [
      ...state.snapshot.tasks,
      ...state.savedPlan.tasks,
      ...(proposal?.tasks ?? []),
    ].map(({ id, title }) => [id, title || id]),
  );
  const objectNames = new Map(
    [...state.savedPlan.objects, ...(proposal?.objects ?? [])].map(
      ({ id, name }) => [id, name || id],
    ),
  );
  const adoptDisabled =
    submitting || state.operation !== "idle" || block !== null;
  return (
    <section className="object-task-record" aria-label="审阅规划提案">
      <h4>审阅规划提案</h4>
      <p className="object-task-prompt">{session.input.goal}</p>
      {session.input.acceptance && (
        <p className="object-task-prompt">
          整体验收要求：{session.input.acceptance}
        </p>
      )}
      <p>
        依据计划版本 {session.input.expectedPlanRevision} · 草稿版本{" "}
        {session.input.expectedDraftRevision}。采纳只追加到草稿，保留已有内容；
        不提交任务，也不开始执行。
      </p>
      {block && <p role="alert">{block}</p>}
      {proposal && (
        <>
          <p>
            新增 {proposal.objects.length} 个对象 · {proposal.tasks.length}{" "}
            项任务 · {proposal.assumptions.length} 条假设
          </p>
          {!!proposal.objects.length && (
            <ul aria-label="新增对象">
              {proposal.objects.map((object) => (
                <li key={object.id}>
                  {object.name}（{object.category}）
                </li>
              ))}
            </ul>
          )}
          {!!proposal.tasks.length && (
            <ol aria-label="新增任务">
              {proposal.tasks.map((task) => (
                <li key={task.id}>
                  <details>
                    <summary>
                      {task.title} · {granularityLabels[task.granularity]} ·{" "}
                      {task.requirement === "optional" ? "可选" : "必要"}
                    </summary>
                    <p className="object-task-prompt">{task.prompt}</p>
                    <p className="object-task-prompt">
                      验收：{task.acceptance || "未填写"}
                    </p>
                    {task.objectId && (
                      <p>
                        对象：{objectNames.get(task.objectId) ?? task.objectId}
                      </p>
                    )}
                    {task.parentTaskId && (
                      <p>
                        父任务：
                        {taskNames.get(task.parentTaskId) ?? task.parentTaskId}
                      </p>
                    )}
                    {!!task.dependsOn.length && (
                      <p>
                        依赖：
                        {task.dependsOn
                          .map((id) => taskNames.get(id) ?? id)
                          .join("、")}
                      </p>
                    )}
                    {task.pendingPlanning && (
                      <p className="object-task-prompt">
                        待规划：{task.pendingPlanning}
                      </p>
                    )}
                  </details>
                </li>
              ))}
            </ol>
          )}
          {!!proposal.assumptions.length && (
            <ul aria-label="新增假设">
              {proposal.assumptions.map((item) => (
                <li key={item.id}>
                  <p className="object-task-prompt">
                    {item.statement}（{sourceLabels[item.source]}）
                  </p>
                  <p className="object-task-prompt">依据：{item.basis}</p>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
      <div className="object-task-editor-actions">
        <button
          disabled={adoptDisabled}
          onClick={() => {
            if (!adoptDisabled) onAdopt();
          }}
        >
          采纳提案到草稿
        </button>
        <button
          disabled={submitting}
          onClick={() => {
            if (!submitting) onDiscard();
          }}
        >
          放弃这份提案
        </button>
      </div>
    </section>
  );
}
