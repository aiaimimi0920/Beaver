import assert from "node:assert/strict";
import test from "node:test";
import {
  bindFeedbackSelection,
  feedbackDraftScope,
  matchingFeedbackSelection,
  MAX_FEEDBACK_DRAFTS,
  MAX_FEEDBACK_DRAFT_TEXT,
  ValidationFeedbackDrafts,
} from "../src/ui/validation/feedback-review-drafts";

const run = {
  projectId: "a",
  id: "run-one",
  snapshotId: "candidate-snapshot",
  evidence: [{ id: "shot", sha256: "a".repeat(64) }],
};
const key = feedbackDraftScope(run);
const attachment = bindFeedbackSelection(run, {
  evidenceId: "shot",
  region: [0.2, 0.2, 0.42, 0.46],
});
const fields = { text: "保留原图草稿", parent: "fixture", mode: "child" };

test("run history retains only its own draft and the identical evidence receipt", () => {
  const drafts = new ValidationFeedbackDrafts();
  drafts.edit(key, fields, attachment);
  for (const other of [
    { ...run, projectId: "different" },
    { ...run, id: "run-two" },
    { ...run, snapshotId: "different" },
  ])
    assert.equal(drafts.get(feedbackDraftScope(other)), undefined);
  const stored = drafts.get(key)!;
  assert.deepEqual(stored.fields, fields);
  assert.deepEqual(
    matchingFeedbackSelection(run, stored.attachment),
    attachment.selection,
  );
  assert.equal(
    matchingFeedbackSelection(
      {
        ...run,
        evidence: [{ id: "shot", sha256: "b".repeat(64) }],
      },
      stored.attachment,
    ),
    null,
  );
  assert.equal(
    matchingFeedbackSelection({ ...run, evidence: [] }, stored.attachment),
    null,
  );
  assert.equal(drafts.get(key)?.fields.text, fields.text);
});

test("only the exact successful submission clears text, not a newer edit or explicit rebind", () => {
  const drafts = new ValidationFeedbackDrafts();
  const other = feedbackDraftScope({ ...run, id: "run-two" });
  drafts.edit(key, fields, attachment);
  drafts.edit(other, { ...fields, text: "另一轮" }, attachment);
  const older = drafts.get(key)!;
  drafts.edit(key, { ...fields, text: "发送后又编辑" }, attachment);
  drafts.complete(key, older);
  assert.equal(drafts.get(key)?.fields.text, "发送后又编辑");
  const beforeRebind = drafts.get(key)!;
  drafts.changeAttachment(
    key,
    bindFeedbackSelection(run, { evidenceId: "shot" }),
  );
  drafts.complete(key, beforeRebind);
  assert.equal(drafts.get(key)?.fields.text, "发送后又编辑");
  drafts.complete(key, drafts.get(key)!);
  assert.equal(drafts.get(key)?.fields.text, "");
  assert.equal(drafts.get(key)?.fields.mode, "child");
  assert.equal(drafts.get(other)?.fields.text, "另一轮");
});

test("cache is bounded without persisting or allocating drafts for ordinary viewing", () => {
  const drafts = new ValidationFeedbackDrafts();
  drafts.changeAttachment(key, attachment);
  assert.equal(drafts.get(key), undefined);
  for (let n = 0; n <= MAX_FEEDBACK_DRAFTS; n++)
    drafts.edit(
      String(n),
      { ...fields, text: "x".repeat(MAX_FEEDBACK_DRAFT_TEXT + 1) },
      attachment,
    );
  assert.equal(drafts.get("0"), undefined);
  assert.ok(drafts.get("1"));
  assert.equal(
    drafts.get(String(MAX_FEEDBACK_DRAFTS))?.fields.text.length,
    MAX_FEEDBACK_DRAFT_TEXT,
  );
});
