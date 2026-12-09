import type { Evidence, Selection, ValidationRun } from "./types";

export const MAX_FEEDBACK_DRAFT_TEXT = 10_000;
export const MAX_FEEDBACK_DRAFTS = 16;

type ReviewRun = Pick<ValidationRun, "projectId" | "id" | "snapshotId"> & {
  evidence: readonly Pick<Evidence, "id" | "sha256">[];
};
export type FeedbackDraftFields = {
  text: string;
  mode: string;
  parent: string;
};
export type BoundFeedbackSelection = {
  selection: Selection;
  sha256?: string;
};
export type FeedbackDraft = {
  fields: FeedbackDraftFields;
  attachment: BoundFeedbackSelection;
};

export const feedbackDraftScope = (
  run: Pick<ReviewRun, "projectId" | "id" | "snapshotId">,
) => JSON.stringify([run.projectId, run.id, run.snapshotId]);

export function bindFeedbackSelection(
  run: ReviewRun,
  selection: Selection,
): BoundFeedbackSelection {
  const evidence = run.evidence.find(
    (item) => item.id === selection.evidenceId,
  );
  return { selection: structuredClone(selection), sha256: evidence?.sha256 };
}

export function matchingFeedbackSelection(
  run: ReviewRun,
  attachment: BoundFeedbackSelection,
): Selection | null {
  const { selection, sha256 } = attachment;
  if (!selection.evidenceId) return {};
  return sha256 &&
    run.evidence.some(
      (item) => item.id === selection.evidenceId && item.sha256 === sha256,
    )
    ? selection
    : null;
}

/** Workbench-local only: no persistence, attachment transfer, or automatic send. */
export class ValidationFeedbackDrafts {
  #drafts = new Map<string, FeedbackDraft>();
  #listeners = new Set<() => void>();

  get(scope: string) {
    return this.#drafts.get(scope);
  }

  subscribe = (listener: () => void) => {
    this.#listeners.add(listener);
    return () => {
      this.#listeners.delete(listener);
    };
  };

  edit(
    scope: string,
    fields: FeedbackDraftFields,
    attachment: BoundFeedbackSelection,
  ) {
    this.#store(scope, {
      fields: {
        ...fields,
        text: fields.text.slice(0, MAX_FEEDBACK_DRAFT_TEXT),
      },
      attachment,
    });
  }

  changeAttachment(scope: string, attachment: BoundFeedbackSelection) {
    const draft = this.get(scope);
    if (draft) this.#store(scope, { fields: draft.fields, attachment });
  }

  complete(scope: string, submitted: FeedbackDraft) {
    if (this.get(scope) !== submitted) return;
    this.#store(scope, {
      ...submitted,
      fields: { ...submitted.fields, text: "" },
    });
  }

  #store(scope: string, draft: FeedbackDraft) {
    this.#drafts.delete(scope);
    if (this.#drafts.size >= MAX_FEEDBACK_DRAFTS)
      this.#drafts.delete(this.#drafts.keys().next().value!);
    this.#drafts.set(scope, draft);
    this.#listeners.forEach((listener) => listener());
  }
}
