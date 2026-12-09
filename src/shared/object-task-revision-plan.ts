import type { ObjectTaskDefinition } from "./object-task-revisions";
import type { ObjectTaskRecord, ObjectTaskSnapshot } from "./object-tasks";

export function revisionTarget(
  snapshot: ObjectTaskSnapshot,
  taskId: string,
): ObjectTaskRecord {
  const task = snapshot.tasks.find((candidate) => candidate.id === taskId);
  if (!task) throw new Error("当前项目中已找不到该任务");
  return task;
}

function scope(
  snapshot: ObjectTaskSnapshot,
  root: string,
  includeDependents: boolean,
): Set<string> {
  const successors = new Map<string, string[]>();
  const link = (from: string, to: string) => {
    const group = successors.get(from);
    if (group) group.push(to);
    else successors.set(from, [to]);
  };
  for (const task of snapshot.tasks) {
    if (task.parentTaskId !== null) link(task.parentTaskId, task.id);
    if (includeDependents)
      for (const prerequisite of task.dependsOn) link(prerequisite, task.id);
  }

  const ids = new Set([root]);
  const pending = [root];
  for (const id of pending) {
    // Even a cancelled row connects downstream nodes; filter it only from the
    // final report, not when finding impacted tasks.
    for (const successor of successors.get(id) ?? []) {
      if (ids.has(successor)) continue;
      ids.add(successor);
      pending.push(successor);
    }
  }
  return ids;
}

export function objectTaskRevisionImpact(
  snapshot: ObjectTaskSnapshot,
  taskId: string,
): string[] {
  const affected = scope(snapshot, taskId, true);
  return snapshot.tasks
    .filter((task) => affected.has(task.id) && task.status !== "cancelled")
    .map((task) => task.id)
    .sort();
}

type IterationRun = ObjectTaskSnapshot["runs"][number];

function ownedRevisionBlock(
  task: ObjectTaskRecord,
  findRun: (id: string | null) => IterationRun | undefined,
): string | undefined {
  if (task.status === "cancelled") return;
  if (task.status !== "planned") return "责任范围中已有任务开始执行";
  if (task.granularity === "coarse") return;
  const run = findRun(task.runId);
  if (!run || run.status !== "planned" || run.baselineVersionId !== null)
    return "责任范围中的迭代已开始、已撤销或已有执行基准，不能修订";
}

/** Derive display hints from the list's indexes; actions still validate the target. */
export function editableObjectTaskIds(
  records: ReadonlyMap<string, ObjectTaskRecord>,
  runs: ReadonlyMap<string, IterationRun>,
): ReadonlySet<string> {
  const blocked = new Set<string>();
  const findRun = (id: string | null) =>
    id === null ? undefined : runs.get(id);
  for (const task of records.values()) {
    if (!ownedRevisionBlock(task, findRun)) continue;
    // An invalid owned task blocks its ancestors, not its dependencies or
    // siblings. Follow ownership through cancelled ancestors too.
    let ancestor: ObjectTaskRecord | undefined = task;
    while (ancestor && !blocked.has(ancestor.id)) {
      blocked.add(ancestor.id);
      ancestor = ancestor.parentTaskId
        ? records.get(ancestor.parentTaskId)
        : undefined;
    }
  }
  const editable = new Set<string>();
  for (const task of records.values()) {
    if (task.status !== "planned" || blocked.has(task.id)) continue;
    if (task.parentTaskId) {
      const parent = records.get(task.parentTaskId);
      if (!parent || parent.status === "cancelled") continue;
    }
    editable.add(task.id);
  }
  return editable;
}

export function requireObjectTaskRevisionEligibility(
  snapshot: ObjectTaskSnapshot,
  taskId: string,
): ObjectTaskRecord {
  const task = revisionTarget(snapshot, taskId);
  if (task.status !== "planned")
    throw new Error("只能修订尚未执行且未撤销的任务");
  if (
    task.parentTaskId &&
    revisionTarget(snapshot, task.parentTaskId).status === "cancelled"
  ) {
    throw new Error("责任父任务已撤销，不能修订该任务");
  }
  const owned = scope(snapshot, taskId, false);
  const findRun = (id: string | null) =>
    snapshot.runs.find((run) => run.id === id);
  for (const candidate of snapshot.tasks) {
    if (!owned.has(candidate.id)) continue;
    const reason = ownedRevisionBlock(candidate, findRun);
    if (reason) throw new Error(reason);
  }
  return task;
}

export function validateObjectTaskRevisionPlan(
  snapshot: ObjectTaskSnapshot,
  taskId: string,
  definition: ObjectTaskDefinition,
): void {
  requireObjectTaskRevisionEligibility(snapshot, taskId);
  const tasks = new Map(snapshot.tasks.map((task) => [task.id, task]));
  for (const id of definition.dependsOn) {
    if (id === taskId) throw new Error("任务不能依赖自身");
    const dependency = tasks.get(id);
    if (!dependency || dependency.status === "cancelled")
      throw new Error(`依赖任务 ${id} 已撤销或不存在，请更换依赖`);
  }
  const remaining = new Map<string, number>();
  const dependents = new Map<string, string[]>();
  for (const task of snapshot.tasks) {
    const dependencies =
      task.id === taskId ? definition.dependsOn : task.dependsOn;
    remaining.set(task.id, dependencies.length);
    for (const id of dependencies) {
      if (!tasks.has(id)) throw new Error(`依赖任务 ${id} 不存在`);
      const items = dependents.get(id) ?? [];
      items.push(task.id);
      dependents.set(id, items);
    }
  }
  const ready = [...remaining]
    .filter(([, count]) => count === 0)
    .map(([id]) => id);
  for (const id of ready) {
    for (const dependent of dependents.get(id) ?? []) {
      const count = remaining.get(dependent)! - 1;
      remaining.set(dependent, count);
      if (count === 0) ready.push(dependent);
    }
  }
  if (ready.length !== tasks.size) throw new Error("修订后的依赖存在环路");
}
