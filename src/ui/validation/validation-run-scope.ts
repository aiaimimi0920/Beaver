import type { ValidationRun } from "./types";

/** The association belongs to a frozen run, not the flow's current definition. */
export function validationRunMatchesTask(
  run: Pick<ValidationRun, "kind" | "taskId" | "flow">,
  taskId: string,
): boolean {
  if (!taskId || run.taskId === taskId) return true;
  if (run.kind === "code") return false;
  const assigned = run.flow?.definition?.taskIds;
  return Array.isArray(assigned) && assigned.includes(taskId);
}

export function indexValidationRuns(
  runs: readonly ValidationRun[],
  taskId: string,
) {
  let code: ValidationRun | undefined;
  const byFlow = new Map<string, ValidationRun>();
  // Keep the service's newest-first order, including equal-time records.
  for (const run of runs) {
    if (!validationRunMatchesTask(run, taskId)) continue;
    if (run.kind === "code") {
      code ??= run;
      continue;
    }
    const id = run.flow?.id;
    if (id !== undefined && !byFlow.has(id)) byFlow.set(id, run);
  }
  return { code, byFlow };
}
