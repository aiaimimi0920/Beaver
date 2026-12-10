import type { Task } from "../shared/types";

type ChangeScope = Pick<Task, "id" | "projectId" | "status" | "changes">;
type FrozenChange = readonly [before: string | null, after: string | null];

export type TaskRollbackIntent = {
  taskId: string;
  projectId: string;
  changes: ReadonlyMap<string, FrozenChange>;
  keep: readonly string[];
};

export function prepareTaskRollback(
  task: ChangeScope,
  keep: readonly string[],
): TaskRollbackIntent | undefined {
  if (task.status !== "completed") return;
  const changes = new Map<string, FrozenChange>();
  for (const change of task.changes) {
    if (!change.path || changes.has(change.path)) return;
    changes.set(change.path, [change.before ?? null, change.after ?? null]);
  }
  if (
    keep.some((path) => !changes.has(path)) ||
    new Set(keep).size !== keep.length
  )
    return;
  return {
    taskId: task.id,
    projectId: task.projectId,
    changes,
    keep: [...keep],
  };
}

export function matchesTaskRollback(
  intent: TaskRollbackIntent,
  task: ChangeScope,
  keep: readonly string[],
) {
  if (
    task.status !== "completed" ||
    task.id !== intent.taskId ||
    task.projectId !== intent.projectId ||
    task.changes.length !== intent.changes.size ||
    keep.length !== intent.keep.length
  )
    return false;
  const retained = new Set(keep);
  if (
    retained.size !== keep.length ||
    !intent.keep.every((path) => retained.has(path))
  )
    return false;
  const seen = new Set<string>();
  for (const change of task.changes) {
    const reviewed = intent.changes.get(change.path);
    if (
      !reviewed ||
      seen.has(change.path) ||
      reviewed[0] !== (change.before ?? null) ||
      reviewed[1] !== (change.after ?? null)
    )
      return false;
    seen.add(change.path);
  }
  return true;
}
