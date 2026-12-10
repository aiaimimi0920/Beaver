import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  ConfirmEvidence,
  evidenceConfirmationScope,
  planEvidenceConfirmation,
  type EvidenceConfirmationIntent,
} from "../src/ui/validation/ConfirmEvidence";
import {
  evidenceMediaKey,
  isReadableEvidence,
} from "../src/ui/validation/EvidenceMedia";
import type { ValidationRun } from "../src/ui/validation/types";

const image = {
  id: "frozen-image",
  file: "frame.png",
  sha256: "a".repeat(64),
  kind: "image",
  point: "capture",
  start: 2,
  end: 2,
  references: [],
  state: {},
};
const video = {
  ...image,
  id: "frozen-video",
  file: "movie.webm",
  sha256: "b".repeat(64),
  kind: "video",
  point: "recording",
  start: 0,
  end: 4,
};

function fixture(): ValidationRun {
  return {
    id: "run",
    projectId: "project",
    snapshotId: "frozen-snapshot",
    kind: "visual",
    status: "completed",
    phase: "completed",
    verdict: "needsReview",
    managed: true,
    taskId: null,
    releaseId: null,
    createdAt: "2026-01-01",
    finishedAt: "2026-01-01",
    flow: null,
    baselineId: null,
    runnerVersion: "fixture",
    engineVersion: "fixture",
    completedSteps: 1,
    error: null,
    log: "",
    evidence: [{ ...image }, { ...video }],
    code: null,
    judgments: [],
    confirmations: [],
  };
}

function render(run: ValidationRun, intent: EvidenceConfirmationIntent) {
  return renderToStaticMarkup(
    createElement(ConfirmEvidence, {
      run,
      intent,
      busy: false,
      close: () => assert.fail("rendering does not close the reviewer"),
      saved: () => assert.fail("rendering does not refresh the data"),
      mutate: async () => assert.fail("rendering does not confirm evidence"),
    }),
  );
}

test("opening a confirmation requires one exact selected frame and never defaults to all", () => {
  const run = fixture();
  const scope = evidenceConfirmationScope(run);
  assert.ok(scope);
  for (const selection of [undefined, "", "removed", "not-a-file"])
    assert.equal(planEvidenceConfirmation(scope, selection), undefined);
  const intent = planEvidenceConfirmation(scope, image.id);
  assert.ok(intent);
  const page = render(run, intent);
  assert.equal((page.match(/checked=""/g) ?? []).length, 1);
  assert.match(page, /<button>选中全部画面<\/button>/);
  assert.match(
    page,
    /<button class="primary">我已查看，确认所选画面正确<\/button>/,
  );
});

test("changed evidence, snapshot or integrity blocks submitting the pre-open intent", () => {
  const original = fixture();
  const intent = planEvidenceConfirmation(
    evidenceConfirmationScope(original),
    image.id,
  );
  assert.ok(intent);
  const cases = [
    { ...fixture(), evidence: [{ ...image, sha256: "c".repeat(64) }, video] },
    { ...fixture(), evidence: [{ ...image, start: 1, end: 1 }, video] },
    { ...fixture(), evidence: [{ ...image, file: "moved.png" }, video] },
    { ...fixture(), evidence: [image] },
    { ...fixture(), evidence: [image, { ...video, id: image.id }] },
    { ...fixture(), snapshotId: "another-snapshot" },
    { ...fixture(), projectId: "another-project" },
    { ...fixture(), id: "another-run" },
    { ...fixture(), integrityError: "changed evidence" },
    { ...fixture(), status: "running" },
    { ...fixture(), kind: "objectPreview" },
  ];
  for (const current of cases) {
    const page = render(current, intent);
    assert.match(page, /role="alert">画面回执已变化/);
    assert.doesNotMatch(page, /checked=""/);
    assert.match(
      page,
      /<button class="primary" disabled="">我已查看，确认所选画面正确<\/button>/,
    );
    assert.match(page, /<button disabled="">选中全部画面<\/button>/);
  }
});

test("equivalent receipts in another order keep the selected frame's intent", () => {
  const original = fixture();
  const scope = evidenceConfirmationScope(original);
  const intent = planEvidenceConfirmation(scope, video.id);
  assert.ok(intent);
  const reordered = { ...fixture(), evidence: [video, image] };
  assert.equal(evidenceConfirmationScope(reordered)?.identity, scope?.identity);
  assert.equal(
    (render(reordered, intent).match(/checked=""/g) ?? []).length,
    1,
  );
});

test("only a ready observation of the selected exact media may open a review", () => {
  const run = fixture();
  const key = evidenceMediaKey(run, image);
  const ready = { key, status: "ready" } as const;
  assert.equal(isReadableEvidence(run, image, ready), true);
  assert.equal(isReadableEvidence(run, undefined, ready), false);
  assert.equal(isReadableEvidence(run, video, ready), false);
  assert.equal(
    isReadableEvidence(run, image, { key, status: "pending" }),
    false,
  );
  assert.equal(
    isReadableEvidence(run, image, { key, status: "unavailable" }),
    false,
  );
  assert.equal(
    isReadableEvidence(run, { ...image, file: "replacement.png" }, ready),
    false,
  );
  assert.equal(
    isReadableEvidence(run, { ...image, sha256: "e".repeat(64) }, ready),
    false,
  );
  assert.equal(
    isReadableEvidence({ ...run, projectId: "foreign" }, image, ready),
    false,
  );
  assert.equal(
    isReadableEvidence({ ...run, snapshotId: "replaced" }, image, ready),
    false,
  );
});
