import assert from "node:assert/strict";
import test from "node:test";
import type { Flow } from "../src/ui/validation/flow";
import { newDefinition } from "../src/ui/validation/flow";
import {
  coverageTaskTitles,
  validationRunCounts,
} from "../src/ui/validation/validation-record-summary";
import { running, tone, type ValidationRun } from "../src/ui/validation/types";

const stamp = "2026-12-10T00:00:00Z";
const flow = (id: string, revision = 1): Flow => ({
  id,
  projectId: "fixture",
  revision,
  definition: newDefinition(),
  updatedAt: stamp,
  reason: "",
});
function run(
  id: string,
  flow: Flow | null,
  overrides: Partial<ValidationRun> = {},
): ValidationRun {
  return {
    id: "run-" + id,
    projectId: "fixture",
    taskId: null,
    releaseId: null,
    kind: "visual",
    managed: true,
    createdAt: stamp,
    finishedAt: stamp,
    snapshotId: "snapshot-" + id,
    flow,
    baselineId: null,
    runnerVersion: "",
    engineVersion: "",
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
    ...overrides,
  };
}

function priorCounts(runs: readonly ValidationRun[]) {
  const key = (run: ValidationRun) =>
    run.kind === "code" ? "code" : run.flow?.id;
  const latest = runs.filter(
    (run, index) => runs.findIndex((item) => key(item) === key(run)) === index,
  );
  return {
    active: runs.filter(running).length,
    passed: latest.filter((run) => tone(run) === "good").length,
    attention: latest.filter((run) => ["bad", "attention"].includes(tone(run)))
      .length,
  };
}

test("summary selects the first stored group while counting all pending work", () => {
  const runs = Object.freeze([
    run("failed-latest", flow("door", 1), { status: "failed" }),
    run("historical-pass", flow("door", 2)),
    run("older-active", flow("door", 2), { status: "preparing" }),
    run("code", null, { kind: "code" }),
    run("legacy-id-code", flow("code"), { status: "failed" }),
    run("no-frozen-flow", null, { status: "cancelled" }),
    run("older-no-flow", null),
    run("waiting", flow("entry"), { status: "queued" }),
    run("integrity", flow("boss"), {
      status: "running",
      integrityError: "synthetic mismatch",
    }),
  ]);
  assert.deepEqual(validationRunCounts(runs), {
    active: 3,
    passed: 1,
    attention: 3,
  });
  assert.deepEqual(validationRunCounts(runs), priorCounts(runs));
  assert.deepEqual(validationRunCounts([]), priorCounts([]));
});

test("full 200-run history matches former totals with one grouping read per run", () => {
  const status = ["failed", "completed", "completed", "running", "queued"];
  const verdict = ["userPassed", "needsReview", "autoPassed", "failed"];
  const all = Array.from({ length: 200 }, (_, i) =>
    run(String(i), i % 17 ? flow(String(i % 61), i % 8) : null, {
      kind: i % 31 ? "visual" : "code",
      status: status[i % status.length]!,
      verdict: verdict[i % verdict.length]!,
      ...(i % 19 === 0 ? { integrityError: "synthetic" } : {}),
    }),
  );
  const expected = priorCounts(all);
  let groupReads = 0;
  const counted = all.map((item) => ({
    ...item,
    get kind() {
      groupReads++;
      return item.kind;
    },
  }));
  assert.deepEqual(validationRunCounts(counted), expected);
  assert.equal(groupReads, 200);
});

test("coverage joins first exact task, retains blank and falls back only when missing", () => {
  let reads = 0;
  const tasks = Array.from({ length: 512 }, (_, i) => ({
    get id() {
      reads++;
      return "task-" + i;
    },
    title: i === 5 ? "" : "title " + i,
  }));
  tasks.push({ id: "task-5", title: "later duplicate" });
  const coverage = [511, 5, 399, 399, 513].map((i) => ({
    taskId: "task-" + i,
    status: "completed",
  }));
  const expected = coverage.map(
    ({ taskId }) => tasks.find((task) => task.id === taskId)?.title ?? taskId,
  );
  reads = 0;
  const titles = coverageTaskTitles(coverage, tasks);
  assert.deepEqual(
    coverage.map(({ taskId }) => titles.get(taskId) ?? taskId),
    expected,
  );
  assert.deepEqual(expected, [
    "title 511",
    "",
    "title 399",
    "title 399",
    "task-513",
  ]);
  assert.equal(reads, 512);
  assert.equal(coverageTaskTitles([], tasks).size, 0);
  assert.equal(reads, 512);
});
