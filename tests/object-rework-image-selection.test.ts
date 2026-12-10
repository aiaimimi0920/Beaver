import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  currentReworkImageSource,
  ObjectReworkImageEditor,
} from "../src/ui/object-tasks/ObjectReworkImageEditor";
import { ObjectAttemptFile } from "../src/ui/object-tasks/object-attempt-file";
import { ObjectCandidateReview } from "../src/ui/object-tasks/object-candidate-review";
import { deferred, execution } from "./fixtures/object-attempts";
import { candidateReport } from "./fixtures/object-candidate-review";

const attempt = execution("awaitingGate").attempt;
const a = { path: "draft-a.png", sha256: "a".repeat(64) };
const b = { path: "selection-b.png", sha256: "b".repeat(64) };
const report = candidateReport({
  projectId: "p",
  requestId: "review",
  checkRequestId: "check",
  target: attempt.target,
});
report.files = [a, b].map(({ path, sha256 }) => ({
  path,
  before: null,
  after: sha256,
  owners: [],
  reference: false,
}));

test("refreshing the same candidate keeps the selected B source, not restored A", async () => {
  const reviews = new ObjectCandidateReview("p", attempt, async () => [
    structuredClone(report),
  ]);
  await reviews.refresh();
  const first = reviews.getSnapshot().reports[0]!;
  assert.strictEqual(currentReworkImageSource(first.files, a), a);
  const manuallySelected = currentReworkImageSource(first.files, b);
  await reviews.refresh();
  const second = reviews.getSnapshot().reports[0]!;
  assert.notEqual(first.files, second.files);
  assert.strictEqual(
    currentReworkImageSource(second.files, b),
    manuallySelected,
  );
  assert.strictEqual(manuallySelected, b);
});

test("replaced or removed PNG blocks the attachment and still displays its retained draft identity", () => {
  const attachment = {
    ...b,
    regions: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.4, prompt: "保留 B" }],
  };
  const oldDraft = structuredClone(attachment);
  const moved = report.files.filter((file) => file.path !== b.path);
  const revised = report.files.map((file) =>
    file.path === b.path ? { ...file, after: "f".repeat(64) } : file,
  );
  const viewer = new ObjectAttemptFile(
    {
      projectId: "p",
      runId: attempt.target.runId,
      attemptId: attempt.target.attemptId,
    },
    async () => {
      throw new Error("Do not read a replacement implicitly");
    },
  );
  for (const files of [moved, revised]) {
    assert.equal(currentReworkImageSource(files, attachment), undefined);
    const html = renderToStaticMarkup(
      createElement(ObjectReworkImageEditor, {
        viewer,
        report: { ...report, files },
        disabled: false,
        draft: attachment,
        onChange: () => {},
      }),
    );
    assert.match(html, /已保留原稿，未自动改用新图片/);
    assert.match(html, /selection-b\.png/);
    assert.doesNotMatch(html, /图片框选区域/);
  }
  assert.deepEqual(attachment, oldDraft);
});

test("switching or closing the exact image reader ignores late replies from the old binding", async () => {
  const stale = deferred<void>();
  const next = deferred<void>();
  const requests: unknown[] = [];
  const identity = {
    projectId: "p",
    runId: attempt.target.runId,
    attemptId: attempt.target.attemptId,
  };
  const viewer = new ObjectAttemptFile(identity, async (_method, request) => {
    requests.push(request);
    const path = (request as { path: string }).path;
    await (path === a.path ? stale.promise : next.promise);
    return { request, byteCount: 0, content: { kind: "binary" } };
  });
  const readingA = viewer.open("output", a.path, a.sha256);
  viewer.cancel();
  const readingB = viewer.open("output", b.path, b.sha256);
  stale.resolve();
  await readingA;
  assert.equal(viewer.getSnapshot().request?.path, b.path);
  assert.equal(viewer.getSnapshot().response, null);
  viewer.cancel();
  next.resolve();
  await readingB;
  assert.equal(viewer.getSnapshot().request, null);
  assert.deepEqual(
    requests,
    [a, b].map((source) => ({ ...identity, checkpoint: "output", ...source })),
  );
});

test("only the exact failed or pending PNG read exposes retry without giving up the retained draft", async () => {
  const response = deferred<never>();
  const viewer = new ObjectAttemptFile(
    {
      projectId: "p",
      runId: attempt.target.runId,
      attemptId: attempt.target.attemptId,
    },
    async () => response.promise,
  );
  const draft = {
    ...a,
    regions: [{ x: 0.1, y: 0.2, width: 0.3, height: 0.4, prompt: "保留 A" }],
  };
  const markup = (candidate = report, disabled = false, image = draft) =>
    renderToStaticMarkup(
      createElement(ObjectReworkImageEditor, {
        viewer,
        report: candidate,
        disabled,
        draft: image,
        onChange: () => {},
      }),
    );
  const waiting = viewer.open("output", a.path, a.sha256);
  assert.match(markup(), /正在读取冻结图片/);
  assert.match(
    markup(),
    /<button type="button" disabled="">重试读取同一冻结 PNG<\/button>/,
  );

  response.reject(new Error("OBJECT_ATTEMPT_FILE_BLOB_UNAVAILABLE"));
  await waiting;
  assert.match(
    markup(),
    /role="alert">Error: OBJECT_ATTEMPT_FILE_BLOB_UNAVAILABLE/,
  );
  assert.match(
    markup(),
    /<button type="button">重试读取同一冻结 PNG<\/button>/,
  );
  assert.match(
    markup(report, true),
    /<button type="button" disabled="">重试读取同一冻结 PNG<\/button>/,
  );
  const other = markup(report, false, { ...draft, ...b });
  assert.doesNotMatch(
    other,
    /OBJECT_ATTEMPT_FILE_BLOB_UNAVAILABLE|重试读取同一冻结 PNG/,
  );
  const replaced = structuredClone(report);
  replaced.files[0]!.after = "f".repeat(64);
  const blocked = markup(replaced);
  assert.match(blocked, /已保留原稿，未自动改用新图片/);
  assert.doesNotMatch(
    blocked,
    /OBJECT_ATTEMPT_FILE_BLOB_UNAVAILABLE|重试读取同一冻结 PNG/,
  );
  assert.equal(draft.regions[0]!.prompt, "保留 A");
});
