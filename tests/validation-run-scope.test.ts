import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import type { Flow } from "../src/ui/validation/flow";
import { FlowList } from "../src/ui/validation/FlowList";
import type { ValidationRun } from "../src/ui/validation/types";
import {
  indexValidationRuns,
  validationRunMatchesTask,
} from "../src/ui/validation/validation-run-scope";

const createdAt = "2026-01-01T00:00:00Z";
const oldFlow: Flow = {
  id: "scene",
  projectId: "fixture",
  revision: 1,
  updatedAt: createdAt,
  reason: "",
  definition: {
    key: "scene",
    name: "Fixture bridge gate",
    category: "feature",
    purpose: "Check the lighting",
    entry: "",
    taskIds: ["a"],
    config: {
      width: 640,
      height: 360,
      fps: 24,
      seed: 1,
      locale: "en",
      saves: [],
      threshold: 0.98,
      masks: [],
    },
    steps: [],
    video: false,
    references: [],
    retiredReason: "",
  },
};
const currentFlow = {
  ...oldFlow,
  revision: 2,
  definition: { ...oldFlow.definition, taskIds: ["b"] },
};

function record(
  id: string,
  flow: Flow | null,
  patch: Partial<ValidationRun> = {},
): ValidationRun {
  return {
    id,
    flow,
    projectId: "fixture",
    taskId: null,
    releaseId: null,
    kind: "visual",
    managed: true,
    createdAt,
    finishedAt: createdAt,
    snapshotId: "frozen",
    baselineId: null,
    runnerVersion: "fixture",
    engineVersion: "fixture",
    status: "completed",
    phase: "completed",
    completedSteps: 1,
    verdict: "autoPassed",
    error: null,
    log: "",
    evidence: [],
    code: null,
    judgments: [],
    confirmations: [],
    ...patch,
  };
}

test("task projections keep service order and independently select the latest frozen match", () => {
  const passA = record("pass-a", oldFlow);
  const failB = record("fail-b", currentFlow, { status: "failed" });
  const earlierB = record("pass-b", currentFlow);
  const direct = record(
    "direct",
    { ...currentFlow, id: "explicit" },
    { taskId: "c" },
  );
  const runs = Object.freeze([passA, failB, earlierB, direct]);
  assert.equal(indexValidationRuns(runs, "").byFlow.get("scene"), passA);
  assert.equal(indexValidationRuns(runs, "a").byFlow.get("scene"), passA);
  assert.equal(indexValidationRuns(runs, "b").byFlow.get("scene"), failB);
  assert.equal(indexValidationRuns(runs, "c").byFlow.get("scene"), undefined);
  assert.equal(indexValidationRuns(runs, "c").byFlow.get("explicit"), direct);
  assert.equal(validationRunMatchesTask(direct, "b"), true);
});

test("missing frozen flow information cannot be borrowed from current assignment", () => {
  const explicitOrphan = record("missing-flow", null, { taskId: "a" });
  const codeA = record("code-a", null, { kind: "code", taskId: "a" });
  const codeB = record("code-b", null, { kind: "code", taskId: "b" });
  assert.equal(validationRunMatchesTask(explicitOrphan, "a"), true);
  assert.equal(validationRunMatchesTask(explicitOrphan, "b"), false);
  const a = indexValidationRuns([explicitOrphan, codeA, codeB], "a");
  assert.equal(a.byFlow.size, 0);
  assert.equal(a.code, codeA);
  assert.equal(indexValidationRuns([codeA, codeB], "b").code, codeB);
});

test("a current assignment without evidence stays visible without claiming the previous task passed", () => {
  function sidebar(taskId: string, runs: ValidationRun[]) {
    return renderToStaticMarkup(
      createElement(FlowList, {
        flows: [currentFlow],
        runs,
        tasks: [],
        taskId,
        changeTask: () => {},
        selected: "",
        select: () => {},
      }),
    );
  }
  const prior = record("former-task", oldFlow);
  const history = sidebar("a", [prior]);
  assert.match(history, /Fixture bridge gate.*自动对比通过.*旧流程结果/);
  const unrun = sidebar("b", [prior]);
  assert.match(unrun, /Fixture bridge gate.*尚未运行/);
  assert.doesNotMatch(unrun, /自动对比通过/);
  assert.doesNotMatch(sidebar("c", [prior]), /Fixture bridge gate/);
});
