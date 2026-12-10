import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import {
  candidateModelTarget,
  openCandidateOutput,
} from "../src/ui/object-tasks/ObjectCandidateReviewFiles";
import {
  candidateReviewModelScope,
  ObjectCandidateReviewPanel,
} from "../src/ui/object-tasks/ObjectCandidateReviewPanel";
import { deferred, execution, session } from "./fixtures/object-attempts";
import { candidateReport } from "./fixtures/object-candidate-review";

const attempt = execution("awaitingGate").attempt;
const request = {
  projectId: "p",
  requestId: "original-review",
  checkRequestId: "check",
  target: attempt.target,
};

test("blank frozen criteria stay visibly missing without changing receipt or actual results", async () => {
  const saved = candidateReport(request, 1);
  saved.stages.unshift(
    {
      taskId: "older-fine",
      title: "老版空白阶段",
      revision: 1,
      status: "accepted",
      acceptance: " \t \n　",
    },
    {
      taskId: "manual-fine",
      title: "人工验收阶段",
      revision: 2,
      status: "accepted",
      acceptance: "手测后保留原始条件",
    },
  );
  saved.stages.at(-1)!.acceptance = "";
  const frozen = structuredClone(saved);
  const owner = session(async (method) => {
    assert.equal(method, "objectTask.candidateReviews");
    return [saved];
  });
  const review = owner.candidateFor(attempt);
  await review.refresh();
  const html = renderToStaticMarkup(
    createElement(ObjectCandidateReviewPanel, {
      session: review,
      checks: owner.checksFor(attempt),
      execution: owner,
      attempt,
    }),
  );
  assert.equal((html.match(/未填写验收要求/g) ?? []).length, 2);
  assert.match(html, /老版空白阶段[^<]*已接受/);
  assert.match(html, /Movement[^<]*等待人工接受/);
  assert.match(html, /手测后保留原始条件/);
  assert.match(html, /checkpoint-integrity：通过/);
  assert.doesNotMatch(html, /aria-label="按审阅意见返工"/);
  assert.match(html, /aria-label="最终接受与发布"/);
  assert.deepEqual(review.getSnapshot().reports, [frozen]);
  assert.deepEqual(saved, frozen);
});

test("candidate review exposes a direct action only for rows in its own frozen output", async () => {
  const saved = candidateReport(request);
  saved.files.push({
    ...saved.files[0]!,
    path: "removed-from-output.gd",
    after: null,
  });
  const calls: string[] = [];
  const owner = session(async (method) => {
    calls.push(method);
    return [saved];
  });
  const review = owner.candidateFor(attempt);
  await review.refresh();
  const html = renderToStaticMarkup(
    createElement(ObjectCandidateReviewPanel, {
      session: review,
      checks: owner.checksFor(attempt),
      execution: owner,
      attempt,
    }),
  );
  assert.match(html, /aria-label="查看候选输出：hero\.gd"/);
  assert.match(html, /removed-from-output\.gd · 删除/);
  assert.doesNotMatch(
    html,
    /aria-label="查看候选输出：removed-from-output\.gd"/,
  );
  assert.deepEqual(calls, ["objectTask.candidateReviews"]);
});

test("row preview pins the exact output path and digest, not a baseline or another review's selection", async () => {
  const saved = candidateReport(request);
  saved.files.push(
    { ...saved.files[0]!, path: "data/later.txt", after: "e".repeat(64) },
    { ...saved.files[0]!, path: "deleted.txt", after: null },
  );
  const second = structuredClone(saved);
  second.request.requestId = "second-review";
  const reads: {
    input: Record<string, unknown>;
    reply: ReturnType<typeof deferred<unknown>>;
  }[] = [];
  const owner = session(async (method, input) => {
    if (method === "objectTask.candidateReviews") return [saved, second];
    assert.equal(method, "objectTask.attemptFile");
    const reply = deferred<unknown>();
    reads.push({ input: input as Record<string, unknown>, reply });
    return reply.promise;
  });
  const review = owner.candidateFor(attempt);
  await review.refresh();
  const viewer = owner.filesFor(
    attempt,
    `candidate:${saved.request.requestId}`,
  );
  const otherViewer = owner.filesFor(
    attempt,
    `candidate:${second.request.requestId}`,
  );
  assert.notStrictEqual(viewer, otherViewer);
  assert.notStrictEqual(viewer, owner.filesFor(attempt));
  assert.notStrictEqual(
    viewer,
    owner.filesFor(attempt, `feedback:${saved.request.requestId}`),
  );
  assert.equal(openCandidateOutput(viewer, saved.files[2]!), undefined);
  assert.equal(reads.length, 0);

  const first = openCandidateOutput(viewer, saved.files[0]!);
  const latest = openCandidateOutput(viewer, saved.files[1]!);
  assert.deepEqual(reads[0]!.input, {
    projectId: "p",
    runId: "run-hero",
    attemptId: "attempt-1",
    checkpoint: "output",
    path: "hero.gd",
    sha256: "d".repeat(64),
  });
  assert.deepEqual(reads[1]!.input, {
    ...reads[0]!.input,
    path: "data/later.txt",
    sha256: "e".repeat(64),
  });
  const resolve = (index: number, text: string, override = {}) =>
    reads[index]!.reply.resolve({
      request: { ...reads[index]!.input, ...override },
      byteCount: text.length,
      content: { kind: "text", text },
    });
  resolve(1, "Frozen candidate content");
  await latest;
  resolve(0, "Late obsolete content");
  await first;
  assert.equal(otherViewer.getSnapshot().request, null);
  const render = () =>
    renderToStaticMarkup(
      createElement(ObjectCandidateReviewPanel, {
        session: review,
        checks: owner.checksFor(attempt),
        execution: owner,
        attempt,
      }),
    );
  let html = render();
  assert.match(
    html,
    /aria-label="查看候选输出：data\/later\.txt" aria-expanded="true"/,
  );
  assert.equal((html.match(/Frozen candidate content/g) ?? []).length, 1);
  assert.doesNotMatch(html, /Late obsolete content/);

  const stale = openCandidateOutput(viewer, saved.files[1]!);
  resolve(2, "Wrong frozen content", { sha256: saved.files[1]!.before });
  await stale;
  html = render();
  assert.match(html, /冻结文件响应与所选文件不匹配/);
  assert.doesNotMatch(html, /Wrong frozen content/);
});

test("candidate review presents a direct static model entry only for its frozen current output", async () => {
  const saved = candidateReport(request);
  const model = {
    path: "props/Chair.GLB",
    before: null,
    after: "f".repeat(64),
    owners: ["fine"],
    reference: false,
  };
  saved.files.push(
    model,
    { ...model, path: "removed.gltf", before: "b".repeat(64), after: null },
    { ...model, path: "scene.tscn" },
    { ...model, path: "notes.GLTF.txt" },
  );
  const calls: string[] = [];
  const owner = session(async (method) => {
    calls.push(method);
    return [saved];
  });
  const review = owner.candidateFor(attempt);
  await review.refresh();
  const props = {
    session: review,
    checks: owner.checksFor(attempt),
    execution: owner,
    attempt,
  };
  const html = renderToStaticMarkup(
    createElement(ObjectCandidateReviewPanel, props),
  );
  assert.match(html, /aria-label="查看候选模型预览：props\/Chair\.GLB"/);
  assert.match(html, /aria-label="查看候选输出：props\/Chair\.GLB"/);
  assert.equal((html.match(/aria-label="查看候选模型预览：/g) ?? []).length, 1);
  assert.deepEqual(calls, ["objectTask.candidateReviews"]);
  const mismatch = { ...attempt, target: { ...attempt.target, generation: 2 } };
  const stale = renderToStaticMarkup(
    createElement(ObjectCandidateReviewPanel, { ...props, attempt: mismatch }),
  );
  assert.doesNotMatch(stale, /aria-label="查看候选模型预览：/);
});

test("static preview target derives its exact project, attempt, path and output digest", () => {
  const scope = candidateReviewModelScope("p", attempt, request);
  const file = {
    path: "models/animated.gltf",
    before: "1".repeat(64),
    after: "2".repeat(64),
    owners: [],
    reference: true,
  };
  assert.deepEqual(candidateModelTarget(scope, file), {
    projectId: "p",
    runId: attempt.target.runId,
    attemptId: attempt.target.attemptId,
    checkpoint: "output",
    path: "models/animated.gltf",
    sha256: file.after,
  });
  assert.equal(candidateReviewModelScope("other", attempt, request), undefined);
  assert.equal(
    candidateReviewModelScope(
      "p",
      { ...attempt, outputCaptured: false },
      request,
    ),
    undefined,
  );
  assert.equal(
    candidateModelTarget(scope, { ...file, after: null }),
    undefined,
  );
  assert.equal(
    candidateModelTarget(scope, { ...file, after: "bad" }),
    undefined,
  );
  assert.equal(
    candidateModelTarget(scope, {
      ...file,
      path: "project/scenes/allowed-for-normal-body.tscn",
    }),
    undefined,
  );
});
