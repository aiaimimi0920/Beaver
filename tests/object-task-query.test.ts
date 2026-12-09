import assert from "node:assert/strict";
import test from "node:test";
import { ObjectTaskQuery } from "../src/ui/object-tasks/object-task-query";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

function deferred() {
  let resolve!: (value: unknown) => void;
  let reject!: (reason: unknown) => void;
  const promise = new Promise<unknown>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}

test("object task refresh uses explicit project and ignores older success and failure responses", async () => {
  for (const lateFailure of [false, true]) {
    const requests: ReturnType<typeof deferred>[] = [];
    const query = new ObjectTaskQuery("p", async (method, input) => {
      assert.equal(method, "objectTask.snapshot");
      assert.deepEqual(input, { projectId: "p" });
      const response = deferred();
      requests.push(response);
      return response.promise;
    });
    const first = query.refresh();
    const second = query.refresh();
    const [older, newer] = requests;
    assert.ok(older);
    assert.ok(newer);
    assert.equal(query.getSnapshot().kind, "loading");
    const newest = { ...objectTaskSnapshot(), planRevision: 2 };
    newer.resolve(newest);
    await second;
    if (lateFailure) older.reject(new Error("Old response"));
    else older.resolve(objectTaskSnapshot());
    await first;
    assert.deepEqual(query.getSnapshot(), { kind: "ready", snapshot: newest });
  }
});

test("project switch cancels old updates and starts a separate project snapshot", async () => {
  const response = deferred();
  const oldQuery = new ObjectTaskQuery("old", async () => response.promise);
  let updates = 0;
  const unsubscribe = oldQuery.subscribe(() => {
    updates++;
  });
  const pending = oldQuery.refresh();
  assert.equal(updates, 1);
  oldQuery.cancel();
  const nextQuery = new ObjectTaskQuery("new", async (_method, input) => {
    assert.deepEqual(input, { projectId: "new" });
    return objectTaskSnapshot("new");
  });
  assert.equal(nextQuery.getSnapshot().kind, "loading");
  await nextQuery.refresh();
  response.resolve(objectTaskSnapshot("old"));
  await pending;
  assert.equal(updates, 1);
  unsubscribe();
  assert.deepEqual(nextQuery.getSnapshot(), {
    kind: "ready",
    snapshot: objectTaskSnapshot("new"),
  });
});

test("object task query exposes failures and can refresh to a real empty result", async () => {
  let calls = 0;
  const query = new ObjectTaskQuery("p", async () => {
    calls++;
    if (calls === 1) throw new Error("Project runtime is closed");
    if (calls === 2) return objectTaskSnapshot("wrong-project");
    return {
      planRevision: 0,
      tasks: [],
      runs: [],
      assumptions: [],
      coarseDispatchControls: [],
      dispatchControls: [],
    };
  });
  await query.refresh();
  assert.deepEqual(query.getSnapshot(), {
    kind: "error",
    message: "Project runtime is closed",
  });
  await query.refresh();
  const state = query.getSnapshot();
  assert.equal(state.kind, "error");
  if (state.kind === "error") assert.match(state.message, /不属于当前项目/);
  await query.refresh();
  assert.deepEqual(query.getSnapshot(), {
    kind: "ready",
    snapshot: {
      planRevision: 0,
      tasks: [],
      runs: [],
      assumptions: [],
      coarseDispatchControls: [],
      dispatchControls: [],
    },
  });
});

test("twelve unchanged snapshots leave the open manufacturing view mounted", async () => {
  const source = objectTaskSnapshot();
  const updates: string[] = [];
  let calls = 0;
  const query = new ObjectTaskQuery("p", async () => {
    calls++;
    // Transport creates a new object; this is content equality, not identity.
    return structuredClone(source);
  });
  await query.refresh();
  const ready = query.getSnapshot();
  assert.equal(ready.kind, "ready");
  query.subscribe(() => updates.push(query.getSnapshot().kind));
  for (let count = 0; count < 12; count++) await query.refresh();
  assert.equal(calls, 13);
  assert.deepEqual(updates, [], `Unexpected view updates: ${updates.length}`);
  assert.strictEqual(query.getSnapshot(), ready);
});

test("refresh keeps the ready view and shows same-revision live changes once", async () => {
  const source = objectTaskSnapshot();
  const requests: ReturnType<typeof deferred>[] = [];
  let initial = true;
  const query = new ObjectTaskQuery("p", async () => {
    if (initial) return source;
    const request = deferred();
    requests.push(request);
    return request.promise;
  });
  await query.refresh();
  initial = false;
  const ready = query.getSnapshot();
  const updates: string[] = [];
  query.subscribe(() => updates.push(query.getSnapshot().kind));

  const older = query.refresh();
  const latest = query.refresh();
  assert.strictEqual(query.getSnapshot(), ready);
  const changed = structuredClone(source);
  const medium = changed.tasks.find((task) => task.id === "medium")!;
  const run = changed.runs.find((run) => run.id === medium.runId)!;
  medium.status = run.status = "running";
  // Neither an unchanged plan revision nor unchanged record revisions
  // are sufficient to suppress a changed server snapshot.
  assert.equal(changed.planRevision, source.planRevision);
  requests[1]!.resolve(changed);
  await latest;
  requests[0]!.reject(new Error("Superseded refresh failed"));
  await older;
  assert.deepEqual(updates, ["ready"]);
  assert.deepEqual(query.getSnapshot(), { kind: "ready", snapshot: changed });
});
