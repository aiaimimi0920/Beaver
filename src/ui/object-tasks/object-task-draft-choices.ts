import type { ObjectTaskProposal } from "../../shared/object-tasks";
import type { ObjectTaskWorkspaceState } from "./object-task-workspace";

type ReadyState = Extract<ObjectTaskWorkspaceState, { kind: "ready" }>;

type TaskLevel = ObjectTaskProposal["granularity"];
type DraftParent = Pick<ObjectTaskProposal, "id" | "title" | "granularity">;
type CommittedParent = DraftParent &
  Pick<ReadyState["snapshot"]["tasks"][number], "status">;

type ParentChoice = Pick<DraftParent, "id" | "title">;
type ParentGroup = { options: ParentChoice[]; ids: Set<string> };

function childLevel(parentLevel: TaskLevel): TaskLevel | undefined {
  if (parentLevel === "coarse") return "medium";
  if (parentLevel === "medium") return "fine";
}

export function draftParentChoices(
  tasks: readonly DraftParent[],
  snapshot: readonly CommittedParent[],
) {
  const group = (): ParentGroup => ({ options: [], ids: new Set() });
  const byChild: Record<TaskLevel, ParentGroup> = {
    coarse: group(),
    medium: group(),
    fine: group(),
  };
  const cancelled = new Set<string>();
  const committed: CommittedParent[] = [];
  for (const task of snapshot) {
    if (task.status === "cancelled") cancelled.add(task.id);
    else if (task.status === "planned") committed.push(task);
  }
  for (const task of tasks) {
    const level = childLevel(task.granularity);
    if (!level || cancelled.has(task.id)) continue;
    byChild[level].options.push({ id: task.id, title: task.title });
    byChild[level].ids.add(task.id);
  }
  for (const task of committed) {
    const level = childLevel(task.granularity);
    if (!level || byChild[level].ids.has(task.id)) continue;
    byChild[level].options.push({
      id: task.id,
      title: task.title + "（已提交）",
    });
    byChild[level].ids.add(task.id);
  }
  return { byChild, cancelled };
}

export function unavailableDraftParent(
  choices: ReturnType<typeof draftParentChoices>,
  task: Pick<ObjectTaskProposal, "parentTaskId" | "granularity">,
) {
  const id = task.parentTaskId;
  if (!id || choices.byChild[task.granularity].ids.has(id)) return null;
  const reason = choices.cancelled.has(id) ? "已撤销" : "不可用";
  return { id, title: id + "（" + reason + "，请更换父任务）" };
}

export function objectChoices(state: ReadyState) {
  const planned = state.plan.objects.map(({ id, name }) => ({ id, name }));
  const known = new Set(planned.map(({ id }) => id));
  const committed = state.snapshot.tasks.flatMap((task) =>
    task.objectId && !known.has(task.objectId)
      ? [{ id: task.objectId, name: `${task.objectId}（已提交）` }]
      : [],
  );
  return [...planned, ...committed];
}
