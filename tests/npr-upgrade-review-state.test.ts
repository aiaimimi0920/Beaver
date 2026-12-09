import assert from "node:assert/strict";
import test from "node:test";
import {
  matchesNprInspectionTarget,
  matchesNprReviewReceipt,
  nprUpgradeReview,
  type NprReviewInspection,
} from "../src/ui/npr-upgrade-review-state";

const target = { id: "project", taskId: "face-task" };
const oldWorkflow = {
  id: "npr-character",
  sourceCommit: "a".repeat(40),
  contractSha256: "b".repeat(64),
};
const currentWorkflow = {
  ...oldWorkflow,
  sourceCommit: "c".repeat(40),
  contractSha256: "d".repeat(64),
};
const inspection: NprReviewInspection = {
  target: {
    path: "synthetic-workspace",
    projectId: "project",
    taskId: "face-task",
  },
  runtimeSha256: "e".repeat(64),
  alreadyCurrent: true,
  reviewRequired: true,
  reviewSatisfied: false,
  blockers: [],
  frozenWorkflow: oldWorkflow,
  currentWorkflow,
  latestOperation: { operationId: "operation-1", status: "completed" },
};

function editable(snapshot: NprReviewInspection) {
  const review = nprUpgradeReview(snapshot, target);
  assert.equal(review.kind, "editable");
  if (review.kind !== "editable") throw Error("Expected editable");
  return review;
}

test("loading and wrong project/task inspection never display reviewed or editable state", () => {
  assert.equal(nprUpgradeReview(undefined, target).kind, "none");
  assert.equal(
    matchesNprInspectionTarget(inspection, { ...target, id: "foreign" }),
    false,
  );
  assert.equal(
    nprUpgradeReview(inspection, { ...target, taskId: "ear-task" }).kind,
    "none",
  );
  assert.equal(nprUpgradeReview(inspection, { id: "project" }).kind, "none");
});

test("persisted exact verification survives reopen but newer needs-review is editable", () => {
  const verified = {
    ...inspection,
    reviewRequired: false,
    reviewSatisfied: true,
  };
  assert.equal(nprUpgradeReview(verified, target).kind, "verified");
  assert.equal(
    nprUpgradeReview(
      { ...verified, blockers: ["unrelated task still active"] },
      target,
    ).kind,
    "verified",
  );
  assert.equal(nprUpgradeReview(inspection, target).kind, "editable");
  assert.equal(
    nprUpgradeReview({ ...verified, reviewRequired: true }, target).kind,
    "blocked",
  );
});

test("review actions require proved current runtime and a completed exact operation", () => {
  for (const input of [
    { ...inspection, latestOperation: null },
    {
      ...inspection,
      latestOperation: { operationId: "operation-1", status: "rollingBack" },
    },
    {
      ...inspection,
      latestOperation: { operationId: "operation-1", status: "rolledBack" },
    },
    { ...inspection, alreadyCurrent: false },
    { ...inspection, blockers: ["the project is active"] },
    { ...inspection, runtimeSha256: "not a hash" },
    { ...inspection, currentWorkflow: { id: "npr-character" } },
    { ...inspection, frozenWorkflow: { id: "general" } },
  ]) {
    assert.equal(nprUpgradeReview(input, target).kind, "blocked");
  }
});

test("only the exact project, task, operation, runtime and workflow share draft identity", () => {
  const first = editable(inspection);
  const reorderedKeys = {
    contractSha256: currentWorkflow.contractSha256,
    id: "npr-character",
    sourceCommit: currentWorkflow.sourceCommit,
  };
  assert.equal(
    editable({ ...inspection, currentWorkflow: reorderedKeys }).key,
    first.key,
  );
  assert.notEqual(
    editable({ ...inspection, runtimeSha256: "f".repeat(64) }).key,
    first.key,
  );
  assert.notEqual(
    editable({
      ...inspection,
      latestOperation: { operationId: "operation-2", status: "completed" },
    }).key,
    first.key,
  );
  assert.notEqual(
    editable({
      ...inspection,
      currentWorkflow: { ...currentWorkflow, contractSha256: "1".repeat(64) },
    }).key,
    first.key,
  );
  assert.deepEqual(first.request, {
    id: "project",
    taskId: "face-task",
    operationId: "operation-1",
    expectedRuntimeSha256: inspection.runtimeSha256,
    expectedFrozenWorkflow: oldWorkflow,
    reviewedWorkflow: currentWorkflow,
  });
});

test("only the exact verified receipt can present confirmed status", () => {
  const request = editable(inspection).request;
  const receipt = {
    status: "reviewed",
    reviewId: "review-1",
    taskId: "face-task",
    runtimeSha256: inspection.runtimeSha256,
    workflow: currentWorkflow,
    resumed: false,
  };
  assert.equal(matchesNprReviewReceipt(receipt, request), true);
  for (const bad of [
    null,
    { ...receipt, reviewId: undefined },
    { ...receipt, runtimeSha256: undefined },
    { ...receipt, runtimeSha256: "0".repeat(64) },
    { ...receipt, taskId: "ear-task" },
    { ...receipt, workflow: oldWorkflow },
    { ...receipt, resumed: true },
    { ...receipt, status: "incomplete" },
  ]) {
    assert.equal(matchesNprReviewReceipt(bad, request), false);
  }
});
