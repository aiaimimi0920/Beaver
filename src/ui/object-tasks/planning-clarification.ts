export type PlanningQuestion = {
  id: string;
  question?: string;
  recommended?: string;
  reason?: string;
  importance?: number;
  isSecret?: boolean;
  options?: { label: string; description?: string }[];
};

type PlanningRound = {
  id: string;
  projectId: string;
  roundId: string;
  status: string;
  questions: PlanningQuestion[];
};

export type ClarificationScope = {
  key: string;
  questions: PlanningQuestion[];
};

type ClarificationDraft = {
  scope: string | null;
  answers: ReadonlyMap<string, string>;
};

export const emptyClarificationDraft: ClarificationDraft = {
  scope: null,
  answers: new Map(),
};

export function clarificationScope(
  projectId: string,
  round: PlanningRound | null,
): ClarificationScope | null {
  if (
    round?.status !== "awaitingInput" ||
    round.projectId !== projectId ||
    !round.roundId ||
    !round.id ||
    !Array.isArray(round.questions) ||
    !round.questions.length ||
    round.questions.length > 3 ||
    round.questions.some(
      (item) =>
        !item ||
        typeof item.id !== "string" ||
        !item.id ||
        typeof item.question !== "string" ||
        !item.question.trim() ||
        item.isSecret,
    ) ||
    new Set(round.questions.map(({ id }) => id)).size !==
      round.questions.length ||
    round.questions.some(
      ({ options }) =>
        options != null &&
        (!Array.isArray(options) ||
          options.some(
            (option) =>
              typeof option?.label !== "string" ||
              (option.description != null &&
                typeof option.description !== "string"),
          )),
    )
  )
    return null;
  return {
    key: JSON.stringify([projectId, round.id, round.roundId]),
    questions: round.questions,
  };
}

// Compare the normalized question shown in this round, not just the model's reusable ID.
function questionKey(question: PlanningQuestion) {
  return JSON.stringify([
    question.id,
    question.question,
    question.recommended,
    question.reason,
    question.importance,
    question.options?.map(({ label, description }) => [label, description]),
  ]);
}

export function retainClarificationDraft(
  previous: ClarificationDraft,
  scope: ClarificationScope | null,
): ClarificationDraft {
  if (!scope) return emptyClarificationDraft;
  if (previous.scope !== scope.key)
    return { scope: scope.key, answers: new Map() };
  const keys = new Set(scope.questions.map(questionKey));
  if ([...previous.answers.keys()].every((key) => keys.has(key)))
    return previous;
  return {
    scope: scope.key,
    answers: new Map([...previous.answers].filter(([key]) => keys.has(key))),
  };
}

export function editClarificationDraft(
  previous: ClarificationDraft,
  scope: ClarificationScope,
  question: PlanningQuestion,
  value: string,
): ClarificationDraft {
  const draft = retainClarificationDraft(previous, scope);
  const key = questionKey(question);
  if (!scope.questions.some((active) => questionKey(active) === key))
    return draft;
  const answers = new Map(draft.answers);
  if (value) answers.set(key, value);
  else answers.delete(key);
  return { scope: scope.key, answers };
}

export function clarificationText(
  draft: ClarificationDraft,
  scope: ClarificationScope,
  question: PlanningQuestion,
): string {
  return draft.scope === scope.key
    ? (draft.answers.get(questionKey(question)) ?? "")
    : "";
}

export function clarificationAnswers(
  draft: ClarificationDraft,
  scope: ClarificationScope | null,
): Record<string, string> | null {
  if (!scope) return null;
  const answers = scope.questions.map(
    (question) =>
      [
        question.id,
        clarificationText(draft, scope, question).replace(
          /^[\p{White_Space}\uFEFF]+|[\p{White_Space}\uFEFF]+$/gu,
          "",
        ),
      ] as const,
  );
  if (answers.some(([, answer]) => !answer || answer.length > 10000))
    return null;
  return Object.fromEntries(answers);
}
