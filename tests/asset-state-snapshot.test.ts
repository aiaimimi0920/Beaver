import assert from "node:assert/strict";
import test from "node:test";
import type { AssetWindowState } from "../src/shared/asset-task";
import {
  createAssetActionRunner,
  reconcileAssetWindowState,
} from "../src/ui/asset-task/use-asset-state";

function snapshot() {
  // Concise JSON-shaped fixture; the same revision still covers several
  // independently updated fields in the real state response.
  const id = "asset-task";
  const projectId = "fixture";
  const task = { id, projectId, status: "running", report: "before" };
  return {
    tasks: [task],
    project: { id: projectId, name: "Fixture" },
    task,
    asset: {
      taskId: id,
      projectId,
      phase: "making",
      revision: 3,
      stages: [{ id: "stage", evidence: "old" }],
      feedback: [{ id: "feedback", text: "change", status: "received" }],
      work: {
        attempts: [{ id: "attempt", outputs: { nested: { result: "old" } } }],
      },
    },
  } as unknown as AssetWindowState;
}

test("equivalent wire objects keep the old render snapshot without a second copy", () => {
  const previous = snapshot();
  const fresh = structuredClone(previous);
  assert.notStrictEqual(previous, fresh);
  const reordered = {
    task: fresh.task,
    asset: fresh.asset,
    project: fresh.project,
    tasks: fresh.tasks,
  };
  assert.strictEqual(reconcileAssetWindowState(previous, reordered), previous);
  assert.strictEqual(reconcileAssetWindowState(null, fresh), fresh);
});

test("nested work, feedback, stage, task and project results remain visible at the same asset revision", () => {
  const previous = snapshot();
  for (const edit of [
    (value: AssetWindowState) => {
      value.asset.work!.attempts[0]!.outputs.nested = { result: "new" };
    },
    (value: AssetWindowState) => {
      value.asset.stages[0]!.evidence = "fresh evidence";
    },
    (value: AssetWindowState) => {
      value.asset.feedback[0]!.status = "checking";
    },
    (value: AssetWindowState) => {
      value.task.status = "completed";
    },
    (value: AssetWindowState) => {
      value.project.id = "other-project";
    },
    (value: AssetWindowState) => {
      value.tasks = [];
    },
  ]) {
    const current = structuredClone(previous);
    edit(current);
    assert.equal(current.asset.revision, previous.asset.revision);
    assert.strictEqual(reconcileAssetWindowState(previous, current), current);
  }
});

test("frozen reads still report errors without requesting another full asset snapshot", async () => {
  const events: unknown[] = [];
  const run = createAssetActionRunner(
    async () => {
      events.push("refresh");
    },
    (notice) => events.push(notice),
  );
  await run(
    async () => {
      events.push("read exact bytes");
    },
    undefined,
    "read-only",
  );
  await run(
    async () => {
      throw new Error("frozen hash mismatch");
    },
    "incorrect success",
    "read-only",
  );
  assert.deepEqual(events, [
    "read exact bytes",
    { tone: "error", text: "frozen hash mismatch" },
  ]);
});

test("default actions still refresh in order when a frozen read is pending", async () => {
  const events: unknown[] = [];
  const run = createAssetActionRunner(
    async () => {
      events.push("refresh");
    },
    (notice) => events.push(notice),
  );
  let finish!: () => void;
  const pending = new Promise<void>((resolve) => (finish = resolve));
  const lateRead = run(
    async () => {
      events.push("read started");
      await pending;
      events.push("read finished");
    },
    undefined,
    "read-only",
  );
  await run(async () => {
    events.push("write confirmed");
  }, "saved");
  finish();
  await lateRead;
  assert.deepEqual(events, [
    "read started",
    "write confirmed",
    "refresh",
    { tone: "success", text: "saved" },
    "read finished",
  ]);
});
