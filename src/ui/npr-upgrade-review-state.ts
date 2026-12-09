type Target = { id: string; taskId?: string };

export interface NprReviewInspection {
  target: { path: string; projectId: string; taskId?: string | null };
  runtimeSha256: string;
  alreadyCurrent: boolean;
  blockers: string[];
  reviewRequired: boolean;
  reviewSatisfied?: boolean;
  frozenWorkflow: unknown;
  currentWorkflow: unknown;
  latestOperation?: { operationId: string; status: string } | null;
}

interface ReviewRequest {
  id: string;
  taskId: string;
  operationId: string;
  expectedRuntimeSha256: string;
  expectedFrozenWorkflow: unknown;
  reviewedWorkflow: unknown;
}

type Review =
  | { kind: "none" | "blocked" | "verified" }
  | { kind: "editable"; key: string; request: ReviewRequest };

function record(value: unknown): value is Record<string, unknown> {
  return !!value && typeof value === "object" && !Array.isArray(value);
}

function workflowIdentity(value: unknown) {
  return (
    record(value) &&
    value.id === "npr-character" &&
    typeof value.sourceCommit === "string" &&
    /^[a-f0-9]{40}$/u.test(value.sourceCommit) &&
    typeof value.contractSha256 === "string" &&
    /^[a-f0-9]{64}$/u.test(value.contractSha256)
  );
}

function stable(value: unknown): string {
  return JSON.stringify(value, (_, item: unknown) =>
    record(item)
      ? Object.fromEntries(
          Object.keys(item)
            .sort()
            .map((key) => [key, item[key]]),
        )
      : item,
  );
}

export function matchesNprInspectionTarget(
  inspection: NprReviewInspection | null | undefined,
  target: Target,
): boolean {
  return (
    inspection?.target?.projectId === target.id &&
    (inspection.target.taskId ?? null) === (target.taskId ?? null)
  );
}

export function nprUpgradeReview(
  inspection: NprReviewInspection | undefined,
  target: Target,
): Review {
  if (
    !inspection ||
    !target.taskId ||
    !matchesNprInspectionTarget(inspection, target)
  )
    return { kind: "none" };
  const operation = inspection.latestOperation;
  const exact =
    inspection.alreadyCurrent === true &&
    operation?.status === "completed" &&
    !!operation.operationId &&
    /^[a-f0-9]{64}$/u.test(inspection.runtimeSha256) &&
    workflowIdentity(inspection.frozenWorkflow) &&
    workflowIdentity(inspection.currentWorkflow);
  if (inspection.reviewSatisfied === true)
    return {
      kind:
        exact && inspection.reviewRequired === false ? "verified" : "blocked",
    };
  if (inspection.reviewRequired !== true) return { kind: "none" };
  if (
    !exact ||
    !Array.isArray(inspection.blockers) ||
    inspection.blockers.length !== 0
  )
    return { kind: "blocked" };
  const request = {
    id: target.id,
    taskId: target.taskId,
    operationId: operation.operationId,
    expectedRuntimeSha256: inspection.runtimeSha256,
    expectedFrozenWorkflow: inspection.frozenWorkflow,
    reviewedWorkflow: inspection.currentWorkflow,
  };
  return { kind: "editable", request, key: stable(request) };
}

export function matchesNprReviewReceipt(
  raw: unknown,
  request: ReviewRequest,
): boolean {
  return (
    record(raw) &&
    raw.status === "reviewed" &&
    typeof raw.reviewId === "string" &&
    !!raw.reviewId.trim() &&
    raw.taskId === request.taskId &&
    raw.runtimeSha256 === request.expectedRuntimeSha256 &&
    raw.resumed === false &&
    workflowIdentity(raw.workflow) &&
    stable(raw.workflow) === stable(request.reviewedWorkflow)
  );
}
