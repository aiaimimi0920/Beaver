import {
  objectTaskPlanSchema,
  type ObjectTaskCommitReceipt,
  type ObjectTaskDraft,
  type ObjectTaskPlan,
  type ObjectTaskSnapshot,
} from "../../shared/object-tasks";
import { sameObjectTaskContent } from "./object-task-content";

export type ObjectTaskWorkspaceState =
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | {
      kind: "ready";
      snapshot: ObjectTaskSnapshot;
      plan: ObjectTaskPlan;
      savedPlan: ObjectTaskPlan;
      savedPlanRevision: number;
      draftRevision: number;
      committedRequestId?: string;
      planRevision: number;
      dirty: boolean;
      operation: "idle" | "refreshing" | "saving" | "committing" | "unlocking";
      conflict: "draft" | "plan" | null;
      error: string | null;
      receipt: ObjectTaskCommitReceipt | null;
    };

export function emptyPlan(): ObjectTaskPlan {
  return objectTaskPlanSchema.parse({});
}

export function samePlan(left: ObjectTaskPlan, right: ObjectTaskPlan): boolean {
  return JSON.stringify(left) === JSON.stringify(right);
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function conflictKind(message: string): "draft" | "plan" | null {
  if (message.includes("OBJECT_TASK_DRAFT_REVISION_CONFLICT")) return "draft";
  if (message.includes("OBJECT_TASK_PLAN_REVISION_CONFLICT")) return "plan";
  return null;
}

export function workspaceIsWriting(state: ObjectTaskWorkspaceState): boolean {
  return (
    state.kind === "ready" &&
    ["saving", "committing", "unlocking"].includes(state.operation)
  );
}

export function workspaceFromRemote(
  snapshot: ObjectTaskSnapshot,
  draft: ObjectTaskDraft | null,
): ObjectTaskWorkspaceState {
  const plan = draft?.plan ?? emptyPlan();
  return {
    kind: "ready",
    snapshot,
    plan,
    savedPlan: plan,
    savedPlanRevision: draft?.planRevision ?? snapshot.planRevision,
    draftRevision: draft?.revision ?? 0,
    committedRequestId: draft?.committedRequestId,
    planRevision: draft?.planRevision ?? snapshot.planRevision,
    dirty: false,
    operation: "idle",
    conflict:
      draft &&
      !draft.committedRequestId &&
      draft.planRevision !== snapshot.planRevision
        ? "plan"
        : null,
    error: null,
    receipt: null,
  };
}

export function refreshedWorkspace(
  current: ObjectTaskWorkspaceState,
  snapshot: ObjectTaskSnapshot,
  draft: ObjectTaskDraft | null,
  keepLocal: boolean,
): ObjectTaskWorkspaceState {
  if (!keepLocal || current.kind !== "ready")
    return workspaceFromRemote(snapshot, draft);
  const planConflict = snapshot.planRevision !== current.planRevision;
  const draftConflict =
    !planConflict && (draft?.revision ?? 0) !== current.draftRevision;
  return {
    ...current,
    snapshot,
    operation: "idle",
    conflict: planConflict ? "plan" : draftConflict ? "draft" : null,
    error:
      planConflict || draftConflict
        ? "远端草稿或计划版本已变化；本地编辑仍保留。"
        : null,
  };
}

export function retainUnchangedNotification(
  current: ObjectTaskWorkspaceState,
  next: ObjectTaskWorkspaceState,
): ObjectTaskWorkspaceState {
  if (
    current.kind === "ready" &&
    next.kind === "ready" &&
    current.receipt &&
    current.committedRequestId === next.committedRequestId &&
    current.draftRevision === next.draftRevision
  ) {
    next = { ...next, receipt: current.receipt };
  }
  return sameObjectTaskContent(current, next) ? current : next;
}
