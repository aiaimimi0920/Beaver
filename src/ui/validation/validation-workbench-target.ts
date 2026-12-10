import type { Flow } from "./flow";
import type { ValidationRun } from "./types";

export type WorkbenchSelection = { flowId?: string; runId?: string };
type RecordedRun = Pick<ValidationRun, "id" | "projectId" | "kind" | "flow">;

type WorkbenchChoice =
  | { kind: "code"; flowId: "code"; current?: never; historical?: never }
  | { kind: "history"; flowId: ""; current?: never; historical?: never }
  | { kind: "visual"; flowId: string; current?: Flow; historical?: Flow };

// null is a verified code run; undefined lacks a usable recorded definition.
function recordedFlow(
  projectId: string,
  run?: RecordedRun,
): Flow | null | undefined {
  if (run?.projectId !== projectId) return undefined;
  if (run.kind === "code" && run.flow === null) return null;
  if (run.kind === "visual" && run.flow?.projectId === projectId && run.flow.id)
    return run.flow;
}

export function canRerunValidationHistory(projectId: string, run: RecordedRun) {
  return recordedFlow(projectId, run) !== undefined;
}

export function validationWorkbenchTarget(
  projectId: string,
  selection: WorkbenchSelection,
  flows: readonly Flow[],
  runs: readonly RecordedRun[],
): WorkbenchChoice {
  let flowId = selection.flowId;
  let historical: Flow | undefined;
  if (!flowId && selection.runId) {
    const run = runs.find(
      (entry) => entry.id === selection.runId && entry.projectId === projectId,
    );
    const frozen = recordedFlow(projectId, run);
    if (frozen === null) return { kind: "code", flowId: "code" };
    if (!frozen) return { kind: "history", flowId: "" };
    historical = frozen;
    flowId = historical.id;
  } else if (!flowId || flowId === "code") {
    return { kind: "code", flowId: "code" };
  }
  return {
    kind: "visual",
    flowId,
    historical,
    current: flows.find(
      (flow) => flow.id === flowId && flow.projectId === projectId,
    ),
  };
}

export function validationWorkbenchRunAction(target: WorkbenchChoice) {
  if (target.kind === "code")
    return { method: "validation.code.run", payload: {} };
  const current = target.current;
  if (!current || current.definition.retiredReason) return undefined;
  return {
    method: "validation.flow.run",
    payload: { flowId: current.id, expectedRevision: current.revision },
  };
}
