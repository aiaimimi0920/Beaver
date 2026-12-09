import type {
  DeliveryCandidate,
  DeliveryDecision,
} from "../../shared/asset-delivery";

export type DeliveryScope = { projectId: string; taskId: string };
export type DeliveryReviewMode = "pending" | "approved";
type ReviewTarget = {
  scope: DeliveryScope;
  candidateId: string;
  mode: DeliveryReviewMode;
  key: string;
};
type Draft = { target: ReviewTarget; text: string };
type Selection = { scope: DeliveryScope; candidateId: string };
type Intent = {
  target: ReviewTarget;
  key: string;
  payload: {
    id: string;
    candidateId: string;
    expectedRevision: number;
    decision: DeliveryDecision;
    note: string;
    requestId: string;
  };
};

export function sameDeliveryScope(left: DeliveryScope, right: DeliveryScope) {
  return left.projectId === right.projectId && left.taskId === right.taskId;
}

export function deliveryReviewTarget(
  scope: DeliveryScope,
  candidate: DeliveryCandidate,
  mode: DeliveryReviewMode,
): ReviewTarget | null {
  if (candidate.taskId !== scope.taskId) return null;
  const files = Object.entries(candidate.files).sort(([left], [right]) =>
    left < right ? -1 : left > right ? 1 : 0,
  );
  return {
    scope: { ...scope },
    candidateId: candidate.id,
    mode,
    key: JSON.stringify([
      scope.projectId,
      scope.taskId,
      candidate.id,
      candidate.stageId,
      candidate.templateId,
      candidate.templateVersion,
      candidate.inputCandidates,
      candidate.attemptIds ?? [],
      candidate.threadId,
      candidate.turnId,
      files,
      mode,
    ]),
  };
}

type State = {
  selected: Selection | null;
  draft: Draft | null;
  active: Intent | null;
  applied: { scope: DeliveryScope; revision: number } | null;
};

/** One unsent note per open window. Changing scope never persists or transfers it. */
export class DeliveryReviewDraft {
  private listeners = new Set<() => void>();
  private noteRetry: Intent | null = null;
  private blankRetry: Intent | null = null;
  private state: State = {
    selected: null,
    draft: null,
    active: null,
    applied: null,
  };

  constructor(
    private readonly requestId: () => string = () => crypto.randomUUID(),
  ) {}

  getSnapshot = () => this.state;
  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  private update(value: Partial<State>) {
    this.state = { ...this.state, ...value };
    this.listeners.forEach((listener) => listener());
  }

  select(scope: DeliveryScope, candidateId: string) {
    if (!this.state.active)
      this.update({ selected: { scope: { ...scope }, candidateId } });
  }

  note(target: ReviewTarget | null) {
    const draft = this.state.draft;
    return draft && target?.key === draft.target.key ? draft.text : "";
  }

  edit(target: ReviewTarget, text: string) {
    if (this.state.active) return false;
    if (this.state.draft && this.state.draft.target.key !== target.key)
      return false;
    if (this.state.draft?.text !== text) this.noteRetry = null;
    this.update({
      selected: { scope: target.scope, candidateId: target.candidateId },
      draft: text ? { target, text } : null,
    });
    return true;
  }

  discard(expected: Draft) {
    if (!this.state.active && this.state.draft === expected) {
      this.noteRetry = null;
      this.update({ draft: null });
    }
  }

  maySend(scope: DeliveryScope, revision: number) {
    return (
      !this.state.active &&
      (!this.state.applied ||
        !sameDeliveryScope(this.state.applied.scope, scope) ||
        revision >= this.state.applied.revision)
    );
  }

  begin(
    target: ReviewTarget,
    expectedRevision: number,
    decision: DeliveryDecision,
  ) {
    if (!this.maySend(target.scope, expectedRevision)) return null;
    if ((target.mode === "approved") !== (decision === "reopen")) return null;
    const note = this.note(target);
    if (decision !== "approve" && !note.trim()) return null;
    const key = JSON.stringify([target.key, expectedRevision, decision, note]);
    const retry = note ? this.noteRetry : this.blankRetry;
    const intent =
      retry?.key === key
        ? retry
        : {
            target,
            key,
            payload: {
              id: target.scope.taskId,
              candidateId: target.candidateId,
              expectedRevision,
              decision,
              note,
              requestId: this.requestId(),
            },
          };
    if (note) this.noteRetry = intent;
    else this.blankRetry = intent;
    this.update({ active: intent });
    return intent;
  }

  confirm(intent: Intent, response: unknown) {
    if (this.state.active !== intent) return false;
    const receipt = response as {
      candidateId?: unknown;
      decision?: unknown;
      assetRevision?: unknown;
    } | null;
    const revision = receipt?.assetRevision;
    if (
      receipt?.candidateId !== intent.payload.candidateId ||
      receipt?.decision !== intent.payload.decision ||
      typeof revision !== "number" ||
      !Number.isSafeInteger(revision) ||
      revision <= intent.payload.expectedRevision
    )
      return false;
    if (intent.payload.note) this.noteRetry = null;
    else this.blankRetry = null;
    const draft = this.state.draft;
    this.update({
      applied: { scope: intent.target.scope, revision },
      draft:
        draft?.target.key === intent.target.key &&
        draft.text === intent.payload.note
          ? null
          : draft,
    });
    return true;
  }

  finish(intent: Intent) {
    if (this.state.active === intent) this.update({ active: null });
  }
}
