import assert from "node:assert/strict";
import test from "node:test";
import {
  exactFeedbackReceipt,
  type FeedbackDraft,
} from "../src/ui/asset-task/feedback-draft";

const draft: FeedbackDraft = {
  version: 1,
  submission: {
    id: "asset-task",
    feedbackId: "local-feedback",
    referenceId: "frozen-reference",
    text: "改一下高光",
    timing: "afterRound",
    annotations: [
      {
        kind: "arrow",
        points: [
          [0.02, 0.15],
          [0.27, 0.3],
        ],
      },
    ],
  },
  reference: {
    id: "frozen-reference",
    taskId: "asset-task",
    projectId: "project",
    sha256: "a".repeat(64),
    used: false,
    frame: {
      id: "frozen-frame",
      sessionId: "capture-session",
      generation: "capture-generation",
      sceneRevision: 4,
      viewRevision: 5,
      capturedAt: 29,
      width: 560,
      height: 320,
      viewMatrix: Array.from({ length: 16 }, () => 0),
      projectionMatrix: Array.from({ length: 16 }, () => 0),
    },
    pick: null,
  },
};

function response() {
  return {
    id: draft.submission.feedbackId,
    sourceTaskId: draft.submission.id,
    taskId: draft.submission.id,
    reference: { ...draft.reference, used: true, imagePath: "internal.png" },
    text: draft.submission.text,
    timing: draft.submission.timing,
    annotations: structuredClone(draft.submission.annotations),
    round: 3,
    status: "acknowledged",
    fingerprint: "additional server metadata",
  };
}

test("accepts current and forwarded receipts for the same immutable request", () => {
  const accepted = response();
  assert.deepEqual(exactFeedbackReceipt(accepted, draft), {
    id: "local-feedback",
    taskId: "asset-task",
    round: 3,
  });
  assert.deepEqual(
    exactFeedbackReceipt(
      { ...accepted, status: "forwarded", taskId: "related-task", round: 1 },
      draft,
    ),
    { id: "local-feedback", taskId: "related-task", round: 1 },
  );
  const { id, taskId, projectId, sha256 } = accepted.reference;
  // Legacy files are local. No URL, non-null pick or optional review metadata
  // is needed to acknowledge the original identity.
  assert.deepEqual(
    exactFeedbackReceipt(
      {
        id: accepted.id,
        sourceTaskId: accepted.sourceTaskId,
        taskId: accepted.taskId,
        text: accepted.text,
        timing: accepted.timing,
        annotations: accepted.annotations,
        round: accepted.round,
        reference: { id, taskId, projectId, sha256, imagePath: "internal.png" },
      },
      draft,
    ),
    { id: "local-feedback", taskId: "asset-task", round: 3 },
  );
  const annotation = draft.submission.annotations[0]!;
  assert.doesNotThrow(() =>
    exactFeedbackReceipt(
      {
        ...accepted,
        annotations: [{ points: annotation.points, kind: annotation.kind }],
      },
      draft,
    ),
  );
});

test("wrong identity, frame binding, text, timing, marks and malformed display fields never acknowledge pending feedback", () => {
  const accepted = response();
  const original = structuredClone(draft);
  const mismatch = [
    null,
    undefined,
    { ...accepted, reference: undefined },
    { ...accepted, reference: null },
    { ...accepted, id: "other-feedback" },
    { ...accepted, sourceTaskId: "other-task" },
    { ...accepted, taskId: "" },
    { ...accepted, round: undefined },
    { ...accepted, round: -1 },
    {
      ...accepted,
      reference: { ...accepted.reference, id: "other-reference" },
    },
    { ...accepted, reference: { ...accepted.reference, taskId: "other-task" } },
    {
      ...accepted,
      reference: { ...accepted.reference, projectId: "other-project" },
    },
    {
      ...accepted,
      reference: { ...accepted.reference, sha256: "f".repeat(64) },
    },
    { ...accepted, text: "不同要求" },
    { ...accepted, timing: "now" },
    {
      ...accepted,
      annotations: [
        {
          kind: "arrow",
          points: [
            [0.32, 0.15],
            [0.27, 0.3],
          ],
        },
      ],
    },
  ];
  for (const raw of mismatch)
    assert.throws(() => exactFeedbackReceipt(raw, draft), /已保留原提交/);
  assert.deepEqual(draft, original);
});
