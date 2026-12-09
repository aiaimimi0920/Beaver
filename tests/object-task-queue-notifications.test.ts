import assert from "node:assert/strict";
import test from "node:test";
import type { QueueView } from "../src/shared/object-task-queue";
import { ObjectTaskQueueSession } from "../src/ui/object-tasks/object-task-queue-session";
import { deferred } from "./fixtures/object-attempts";

const view = (projectId = "p", version = "a"): QueueView => ({
  projectId,
  version: version.repeat(64),
  items: ["a", "b", "c"].map((id) => ({
    taskId: id,
    objectId: "object-" + id,
    title: "Asset " + id,
    state: "queued",
    blockers: [],
  })),
});
const settle = () => new Promise<void>((resolve) => setImmediate(resolve));
const method = "objectTask.queueView";

test("100 unchanged validated notifications retain the same ready queue without locking or rerendering", async () => {
  const baseline = view();
  let calls = 0;
  const session = new ObjectTaskQueueSession("p", async (rpc, input) => {
    assert.equal(rpc, method);
    assert.deepEqual(input, { projectId: "p" });
    calls++;
    return structuredClone(baseline);
  });
  await session.refresh();
  const original = session.getSnapshot();
  const phases: string[] = [];
  session.subscribe(() => phases.push(session.getSnapshot().phase));
  for (let i = 0; i < 100; i++) {
    await session.notified();
    assert.equal(session.getSnapshot(), original);
  }
  assert.equal(calls, 101);
  assert.deepEqual(phases, []);

  await session.refresh();
  assert.deepEqual(phases, ["loading", "ready"]);
  assert.equal(calls, 102);
});

test("changed same-version evidence and version-only changes render exactly once and preserve move identity", async () => {
  let current = view();
  const session = new ObjectTaskQueueSession(
    "p",
    async (rpc) => {
      assert.equal(rpc, method);
      return structuredClone(current);
    },
    () => "specific-move",
  );
  await session.refresh();
  const reported: (typeof current)[] = [];
  session.subscribe(() => reported.push(session.getSnapshot().view!));
  current.items[0]!.title = "Renamed asset";
  current.items[0]!.blockers = ["coarsePaused"];
  await session.notified();
  assert.deepEqual(reported, [current]);
  current = { ...current, version: "b".repeat(64) };
  await session.notified();
  assert.equal(reported.length, 2);
  assert.deepEqual(session.getSnapshot().view, current);
  session.preview("c", 1);
  assert.deepEqual(session.getSnapshot().proposal, {
    projectId: "p",
    requestId: "specific-move",
    expectedVersion: current.version,
    taskId: "c",
    previousTaskId: "a",
    nextTaskId: "b",
  });
});

test("a ready queue accepts a move during a read and a changed reply cannot erase that preview", async () => {
  const initial = view();
  const revised = view("p", "b");
  revised.items[0]!.state = "running";
  let reads = 0;
  const response = deferred<QueueView>();
  const session = new ObjectTaskQueueSession(
    "p",
    async (rpc) => {
      assert.equal(rpc, method);
      reads++;
      return reads === 1 ? initial : reads === 2 ? response.promise : revised;
    },
    () => "local-intent",
  );
  await session.refresh();
  const running = session.notified();
  assert.equal(session.getSnapshot().phase, "ready");
  session.preview("c", 0);
  const previous = session.getSnapshot();
  assert.equal(previous.proposal?.requestId, "local-intent");
  response.resolve(revised);
  await running;
  assert.equal(session.getSnapshot(), previous);
  assert.equal(reads, 2);
  session.discard();
  await settle();
  assert.equal(reads, 3);
  assert.deepEqual(session.getSnapshot().view, revised);
  assert.equal(session.getSnapshot().proposal, null);
});

test("notification bursts coalesce to one successor and background errors remain distinct from known state", async () => {
  const held = deferred<QueueView>();
  const changed = view();
  changed.items[0]!.blockers = ["dependencies"];
  let reads = 0;
  const session = new ObjectTaskQueueSession("p", async (rpc) => {
    assert.equal(rpc, method);
    switch (++reads) {
      case 1:
        return view();
      case 2:
        return held.promise;
      case 3:
        return changed;
      default:
        return view("other");
    }
  });
  await session.refresh();
  const busy = session.notified();
  for (let i = 0; i < 12; i++) void session.notified();
  assert.equal(reads, 2);
  held.resolve(view());
  await busy;
  await settle();
  assert.equal(reads, 3);
  assert.deepEqual(session.getSnapshot().view, changed);
  await session.notified();
  assert.equal(session.getSnapshot().phase, "failed");
  assert.match(session.getSnapshot().error, /Queue project mismatch/);
  assert.deepEqual(session.getSnapshot().view, changed);
  session.preview("b", 0);
  assert.equal(session.getSnapshot().proposal, null);
});

test("a superseded background read cannot fail a newer manual review or cancel its exact move", async () => {
  const stale = deferred<QueueView>();
  const newer = view("p", "b");
  let reads = 0;
  const session = new ObjectTaskQueueSession(
    "p",
    async (rpc) => {
      assert.equal(rpc, method);
      reads++;
      if (reads === 1) return view();
      if (reads === 2) return stale.promise;
      return newer;
    },
    () => "newest-version",
  );
  await session.refresh();
  const background = session.notified();
  await session.refresh();
  session.preview("a", 1);
  const ready = session.getSnapshot();
  assert.equal(ready.proposal?.expectedVersion, newer.version);
  stale.reject(new Error("late connection failure"));
  await background;
  assert.equal(session.getSnapshot(), ready);
});

test("disposal drops old project replies and pending notifications without changing another project's proposal", async () => {
  const late = deferred<QueueView>();
  let oldReads = 0;
  const old = new ObjectTaskQueueSession("p", async () =>
    ++oldReads === 1 ? view() : late.promise,
  );
  const incoming = new ObjectTaskQueueSession(
    "next",
    async () => view("next", "b"),
    () => "n",
  );
  await old.refresh();
  const state = old.getSnapshot();
  const pending = old.notified();
  void old.notified();
  old.cancel();
  await incoming.refresh();
  incoming.preview("c", 0);
  const switched = incoming.getSnapshot();
  assert.equal(switched.proposal?.projectId, "next");
  late.resolve(view("p", "c"));
  await pending;
  await settle();
  assert.equal(old.getSnapshot(), state);
  assert.equal(oldReads, 2);
  assert.equal(incoming.getSnapshot(), switched);
});
