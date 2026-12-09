import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import {
  objectTaskDraftSchema,
  objectTaskPlanSchema,
  saveObjectTaskDraftSchema,
  type ObjectTaskDraft,
  type ObjectTaskSnapshot,
  type SaveObjectTaskDraftRequest,
} from "../src/shared/object-tasks";
import { ObjectTaskWorkspace } from "../src/ui/object-tasks/object-task-workspace";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

function plan(title: string) {
  return objectTaskPlanSchema.parse({
    tasks: [
      {
        id: "draft-step",
        granularity: "coarse",
        title,
        prompt: "Improve the opening encounter",
        acceptance: "The encounter is playable",
      },
    ],
  });
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((yes) => {
    resolve = yes;
  });
  return { promise, resolve };
}

async function fixture() {
  const calls: string[] = [];
  const remote = {
    snapshot: objectTaskSnapshot(),
    draft: objectTaskDraftSchema.parse({
      projectId: "p",
      id: "object-task-plan",
      revision: 1,
      planRevision: 1,
      plan: plan("Saved original"),
    }),
    nextSnapshot: null as Promise<ObjectTaskSnapshot> | null,
    save: null as
      | ((request: SaveObjectTaskDraftRequest) => Promise<ObjectTaskDraft>)
      | null,
  };
  const workspace = new ObjectTaskWorkspace("p", async (method, input) => {
    calls.push(method);
    if (method === "objectTask.snapshot") {
      const current = remote.nextSnapshot ?? structuredClone(remote.snapshot);
      remote.nextSnapshot = null;
      return current;
    }
    if (method === "objectTask.getDraft") return structuredClone(remote.draft);
    if (method === "objectTask.saveDraft" && remote.save)
      return remote.save(saveObjectTaskDraftSchema.parse(input));
    throw new Error(`Unexpected method: ${method}`);
  });
  assert.equal(await workspace.refresh(), true);
  calls.length = 0;
  return { workspace, remote, calls };
}

function ready(workspace: ObjectTaskWorkspace) {
  const state = workspace.getSnapshot();
  assert.equal(state.kind, "ready");
  return state;
}

test("unchanged notification reads do not lock or invalidate the open editor", async () => {
  const { workspace, calls } = await fixture();
  const operations: string[] = [];
  workspace.subscribe(() => operations.push(ready(workspace).operation));
  // Previously the notification subscription invoked the explicit refresh.
  for (let count = 0; count < 12; count++) await workspace.refresh();
  assert.equal(calls.length, 24);
  assert.equal(operations.length, 24);
  assert.equal(operations.filter((kind) => kind === "refreshing").length, 12);

  operations.length = 0;
  calls.length = 0;
  const before = workspace.getSnapshot();
  for (let count = 0; count < 12; count++) await workspace.notified();
  assert.equal(calls.length, 24);
  assert.deepEqual(operations, []);
  assert.strictEqual(workspace.getSnapshot(), before);
});

test("notification reads keep intervening edits but surface real conflicts and status changes", async () => {
  const { workspace, remote } = await fixture();
  const pending = deferred<ObjectTaskSnapshot>();
  remote.nextSnapshot = pending.promise;
  remote.draft = { ...remote.draft, revision: 2, plan: plan("Other window") };
  const reading = workspace.notified();
  assert.equal(ready(workspace).operation, "idle");
  workspace.updatePlan(plan("Typing while reading"));
  const next = structuredClone(remote.snapshot);
  next.tasks.find((task) => task.id === "fine")!.status = "running";
  pending.resolve(next);
  await reading;
  const state = ready(workspace);
  assert.deepEqual(state.plan, plan("Typing while reading"));
  assert.equal(state.dirty, true);
  assert.equal(state.draftRevision, 1);
  assert.equal(state.conflict, "draft");
  assert.equal(state.snapshot.planRevision, 1);
  assert.equal(
    state.snapshot.tasks.find((task) => task.id === "fine")?.status,
    "running",
  );
});

test("notifications defer during save and coalesce to one post-save verification", async () => {
  const { workspace, remote, calls } = await fixture();
  const pending = deferred<ObjectTaskDraft>();
  remote.save = async (request) => {
    assert.equal(request.expectedRevision, 1);
    return pending.promise;
  };
  workspace.updatePlan(plan("New saved version"));
  const saving = workspace.save();
  assert.equal(ready(workspace).operation, "saving");
  for (let count = 0; count < 8; count++) await workspace.notified();
  assert.deepEqual(calls, ["objectTask.saveDraft"]);
  remote.draft = {
    ...remote.draft,
    revision: 2,
    plan: plan("New saved version"),
  };
  pending.resolve(remote.draft);
  assert.equal(await saving, true);
  await setImmediate();
  assert.deepEqual(calls, [
    "objectTask.saveDraft",
    "objectTask.snapshot",
    "objectTask.getDraft",
  ]);
  assert.equal(ready(workspace).draftRevision, 2);
  assert.equal(ready(workspace).dirty, false);
  assert.deepEqual(ready(workspace).plan, remote.draft.plan);
});

test("an explicit discard-and-reload wins over in-flight and queued notifications", async () => {
  const { workspace, remote, calls } = await fixture();
  const stale = deferred<ObjectTaskSnapshot>();
  remote.nextSnapshot = stale.promise;
  const reading = workspace.notified();
  workspace.updatePlan(plan("To be explicitly discarded"));

  const reload = deferred<ObjectTaskSnapshot>();
  remote.nextSnapshot = reload.promise;
  remote.draft = { ...remote.draft, revision: 2, plan: plan("Latest saved") };
  const reloading = workspace.reloadDiscardingLocal();
  assert.equal(ready(workspace).operation, "refreshing");
  await workspace.notified();
  assert.equal(calls.length, 4);
  stale.resolve(remote.snapshot);
  await reading;
  assert.equal(ready(workspace).operation, "refreshing");
  reload.resolve(remote.snapshot);
  await reloading;
  await setImmediate();
  assert.equal(calls.length, 6);
  assert.equal(ready(workspace).dirty, false);
  assert.equal(ready(workspace).draftRevision, 2);
  assert.deepEqual(ready(workspace).plan, remote.draft.plan);
});

test("project disposal cancels replays of pending notifications", async () => {
  const { workspace, remote, calls } = await fixture();
  const previous = workspace.getSnapshot();
  const pending = deferred<ObjectTaskSnapshot>();
  remote.nextSnapshot = pending.promise;
  const reading = workspace.notified();
  await workspace.notified();
  workspace.cancel();
  pending.resolve(remote.snapshot);
  await reading;
  await setImmediate();
  assert.equal(calls.length, 2);
  assert.strictEqual(workspace.getSnapshot(), previous);
});
