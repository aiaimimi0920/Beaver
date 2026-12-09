import assert from "node:assert/strict";
import test from "node:test";
import type { DeliveryCandidate } from "../src/shared/asset-delivery";
import {
  DeliveryReviewDraft,
  deliveryReviewTarget,
} from "../src/ui/asset-task/delivery-review-draft";

const scope = { projectId: "p", taskId: "task" };
const newScope = { projectId: "other", taskId: "task" };
const files = { "frame.png": "a".repeat(64), "result.glb": "b".repeat(64) };
const candidate = (id: string): DeliveryCandidate => ({
  id,
  taskId: scope.taskId,
  stageId: "review",
  templateId: "template",
  templateVersion: 1,
  inputCandidates: ["prior"],
  attemptIds: ["attempt"],
  files,
  summary: "summary",
  createdAt: "2026-01-01",
  threadId: "thread",
  turnId: "turn",
  sessionId: "session",
});
const A = deliveryReviewTarget(scope, candidate("a"), "pending")!;
const B = deliveryReviewTarget(scope, candidate("b"), "pending")!;
const foreign = deliveryReviewTarget(newScope, candidate("a"), "pending")!;
const original = "仅修改候选 A 的网格";
const newReview = () => {
  let serial = 0;
  return new DeliveryReviewDraft(() => `request-${++serial}`);
};

test("a draft survives a pane unsubscribe and rebinds only to the same exact frozen candidate", () => {
  const flow = newReview();
  const unmount = flow.subscribe(() => {});
  flow.edit(A, original);
  unmount();
  const same = deliveryReviewTarget(
    scope,
    {
      ...candidate("a"),
      files: {
        "result.glb": files["result.glb"],
        "frame.png": files["frame.png"],
      },
    },
    "pending",
  );
  assert.equal(flow.note(same), original);
  assert.equal(flow.getSnapshot().selected?.candidateId, "a");
  const changedReceipt = deliveryReviewTarget(
    scope,
    { ...candidate("a"), files: { ...files, "frame.png": "c".repeat(64) } },
    "pending",
  );
  assert.equal(flow.note(changedReceipt), "");
  assert.equal(flow.note(foreign), "");
  assert.equal(flow.note(B), "");
  assert.equal(
    deliveryReviewTarget(
      scope,
      { ...candidate("a"), taskId: "other" },
      "pending",
    ),
    null,
  );
});

test("switching candidate/project or approval purpose cannot silently adopt or replace the old note", () => {
  const flow = newReview();
  flow.edit(A, original);
  const approved = deliveryReviewTarget(scope, candidate("a"), "approved")!;
  flow.select(scope, "b");
  assert.equal(flow.getSnapshot().selected?.candidateId, "b");
  assert.equal(flow.edit(B, "新候选草稿"), false);
  assert.equal(flow.edit(foreign, "新项目草稿"), false);
  assert.equal(flow.note(approved), "");
  assert.equal(flow.begin(approved, 23, "reopen"), null);
  assert.equal(flow.begin(B, 21, "reject"), null);
  assert.equal(flow.getSnapshot().draft?.text, original);
  flow.discard(flow.getSnapshot().draft!);
  assert.equal(flow.edit(B, "已明确改写的意见"), true);
  assert.equal(flow.note(B), "已明确改写的意见");
});

test("in-flight sends are serialized across panes and retries retain exact request identity", () => {
  const flow = newReview();
  flow.edit(A, original);
  const first = flow.begin(A, 20, "reject")!;
  assert.equal(flow.begin(A, 20, "reject"), null);
  assert.equal(flow.begin(foreign, 20, "approve"), null);
  assert.equal(flow.edit(A, "不应修改未确认请求"), false);
  flow.discard(flow.getSnapshot().draft!);
  assert.equal(flow.getSnapshot().draft?.text, original);
  flow.finish(first);
  const retry = flow.begin(A, 20, "reject")!;
  assert.equal(retry, first);
  flow.finish(retry);
  flow.edit(A, "作者主动改了旧稿");
  const edited = flow.begin(A, 20, "reject")!;
  assert.notEqual(edited.payload.requestId, first.payload.requestId);
  assert.equal(edited.payload.note, "作者主动改了旧稿");
});

test("only a matching newer receipt clears the sent note and guards the old revision", () => {
  const flow = newReview();
  flow.edit(A, original);
  const first = flow.begin(A, 20, "reject")!;
  assert.equal(
    flow.confirm(first, {
      candidateId: "b",
      assetRevision: 21,
      decision: "reject",
    }),
    false,
  );
  assert.equal(
    flow.confirm(first, {
      candidateId: "a",
      assetRevision: 20,
      decision: "reject",
    }),
    false,
  );
  assert.equal(flow.note(A), original);
  assert.equal(
    flow.confirm(first, {
      candidateId: "a",
      assetRevision: 21,
      decision: "reject",
    }),
    true,
  );
  assert.equal(flow.getSnapshot().draft, null);
  flow.finish(first);
  assert.equal(flow.maySend(scope, 20), false);
  assert.equal(flow.maySend(scope, 21), true);
  assert.equal(flow.begin(A, 20, "approve"), null);
});

test("a separate candidate can be explicitly approved without submitting or clearing the older draft", () => {
  const flow = newReview();
  flow.edit(A, original);
  const oldAttempt = flow.begin(A, 20, "reject")!;
  flow.finish(oldAttempt);
  const second = flow.begin(B, 21, "approve")!;
  assert.equal(second.payload.note, "");
  assert.equal(
    flow.confirm(second, {
      candidateId: "b",
      decision: "approve",
      assetRevision: 22,
    }),
    true,
  );
  flow.finish(second);
  assert.equal(flow.note(A), original);
  assert.equal(flow.note(B), "");
  assert.equal(flow.begin(A, 20, "reject"), null);
});

test("a blank approval in another project leaves the original failed draft replayable", () => {
  const flow = newReview();
  flow.edit(A, original);
  const first = flow.begin(A, 20, "reject")!;
  flow.finish(first);
  const other = flow.begin(foreign, 20, "approve")!;
  assert.equal(other.payload.note, "");
  assert.equal(
    flow.confirm(other, {
      candidateId: "a",
      decision: "approve",
      assetRevision: 21,
    }),
    true,
  );
  flow.finish(other);
  assert.equal(flow.begin(A, 20, "reject"), first);
});
