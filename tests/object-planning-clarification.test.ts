import assert from "node:assert/strict";
import test from "node:test";
import {
  clarificationAnswers,
  clarificationScope,
  clarificationText,
  editClarificationDraft,
  emptyClarificationDraft,
  retainClarificationDraft,
  type PlanningQuestion,
} from "../src/ui/object-tasks/planning-clarification";

const camera = { id: "q1", question: "选择镜头", options: [{ label: "近景" }] };
const material = { id: "q2", question: "选择材质" };
const base = {
  id: "session",
  projectId: "p",
  roundId: "round-1",
  status: "awaitingInput",
  questions: [camera],
};
const current = (
  questions: PlanningQuestion[],
  patch: Partial<typeof base> = {},
) => clarificationScope("p", { ...base, ...patch, questions })!;

test("second clarification sends exactly this round's answers, never old keys", () => {
  const first = current([camera]);
  const round1 = editClarificationDraft(
    emptyClarificationDraft,
    first,
    camera,
    "近景",
  );
  assert.deepEqual(clarificationAnswers(round1, first), { q1: "近景" });
  const round2 = current([material], { roundId: "round-2" });
  const draft = retainClarificationDraft(round1, round2);
  assert.equal(clarificationText(draft, round2, material), "");
  assert.equal(clarificationAnswers(round1, round2), null);
  const filled = editClarificationDraft(draft, round2, material, "  陶瓷  ");
  assert.deepEqual(clarificationAnswers(filled, round2), { q2: "陶瓷" });
});

test("harmless polls retain current drafts; changed text or options under a reused ID never resurrect old answers", () => {
  const first = current([camera, material]);
  let answers = editClarificationDraft(
    emptyClarificationDraft,
    first,
    camera,
    "最初选择",
  );
  answers = editClarificationDraft(answers, first, material, "玻璃");
  const same = current([
    { options: [{ label: "近景" }], question: "选择镜头", id: "q1" },
    { ...material },
  ]);
  assert.strictEqual(retainClarificationDraft(answers, same), answers);
  assert.equal(
    clarificationText(answers, same, same.questions[0]!),
    "最初选择",
  );

  for (const changed of [
    { ...camera, question: "选择空间尺寸" },
    { ...camera, options: [{ label: "远景" }] },
    { ...camera, id: "replacement" },
  ]) {
    const altered = current([changed, material]);
    const retained = retainClarificationDraft(answers, altered);
    assert.equal(clarificationText(retained, altered, changed), "");
    assert.equal(clarificationText(retained, altered, material), "玻璃");
    assert.equal(clarificationAnswers(retained, altered), null);
    const back = retainClarificationDraft(retained, same);
    assert.equal(clarificationText(back, same, camera), "");
  }
});

test("only the current project, session and visible non-secret questions may form a payload", () => {
  const scope = current([camera]);
  const draft = editClarificationDraft(
    emptyClarificationDraft,
    scope,
    camera,
    "only old project",
  );
  assert.equal(clarificationScope("other", base), null);
  assert.equal(
    clarificationScope("p", { ...base, questions: [camera, camera] }),
    null,
  );
  assert.equal(
    clarificationScope("p", {
      ...base,
      questions: [{ ...camera, isSecret: true }],
    }),
    null,
  );
  assert.equal(clarificationScope("p", { ...base, status: "cancelled" }), null);
  assert.equal(
    clarificationAnswers(draft, current([camera], { id: "new-session" })),
    null,
  );
  assert.strictEqual(
    retainClarificationDraft(draft, null),
    emptyClarificationDraft,
  );
  assert.equal(
    clarificationText(retainClarificationDraft(draft, null), scope, camera),
    "",
  );
});

test("blank, missing and oversized answers cannot be sent; unusual valid question IDs are plain data", () => {
  const second = { ...material, id: "__proto__" };
  const scope = current([camera, second]);
  let draft = editClarificationDraft(
    emptyClarificationDraft,
    scope,
    camera,
    "\u0085\uFEFF\n",
  );
  draft = editClarificationDraft(draft, scope, second, "valid");
  assert.equal(clarificationAnswers(draft, scope), null);
  draft = editClarificationDraft(draft, scope, camera, "😀".repeat(5001));
  assert.equal(clarificationAnswers(draft, scope), null);
  draft = editClarificationDraft(draft, scope, camera, "正常回答");
  const payload = clarificationAnswers(draft, scope)!;
  assert.deepEqual(Object.keys(payload), ["q1", "__proto__"]);
  assert.equal(payload.q1, "正常回答");
  assert.equal(payload["__proto__"], "valid");
  assert.equal(Object.getPrototypeOf(payload), Object.prototype);
});
