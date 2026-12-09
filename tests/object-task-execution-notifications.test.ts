import assert from "node:assert/strict";
import test from "node:test";
import { setImmediate } from "node:timers/promises";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { ObjectTaskExecutionDialog } from "../src/ui/object-tasks/ObjectTaskExecutionDialog";
import {
  deferred,
  execution,
  interruptReceipt,
  session,
} from "./fixtures/object-attempts";

test("a completion delivered during an older history read triggers exactly one follow-up", async () => {
  const blocked = deferred<void>();
  const reads: unknown[] = [];
  let latest = execution();
  let inFlight = 0;
  let peak = 0;
  const view = session(async (method, input) => {
    assert.equal(method, "objectTask.attempts");
    reads.push(input);
    const captured = latest;
    peak = Math.max(peak, ++inFlight);
    try {
      if (reads.length === 2) await blocked.promise;
      return [captured];
    } finally {
      inFlight--;
    }
  });
  await view.refresh();
  const older = view.notified();
  assert.equal(view.getSnapshot().refreshing, true);
  latest = execution("awaitingGate");
  for (let i = 0; i < 40; i++) await view.notified();
  assert.equal(reads.length, 2);
  blocked.resolve();
  await older;
  await setImmediate();
  assert.equal(peak, 1);
  assert.deepEqual(
    reads,
    Array.from({ length: 3 }, () => ({ projectId: "p", runId: "run-hero" })),
  );
  const ui = renderToStaticMarkup(
    createElement(ObjectTaskExecutionDialog, { session: view, close() {} }),
  );
  assert.match(ui, /输出已保存，等待验收/);
  assert.doesNotMatch(ui, /冻结记录：执行中|>中断执行<\/button>/);
});

test("a failed manual history read can still consume its pending invalidation", async () => {
  const blocked = deferred<unknown>();
  let reads = 0;
  const view = session(async (method) => {
    assert.equal(method, "objectTask.attempts");
    return ++reads === 1 ? blocked.promise : [execution("interrupted")];
  });
  const manual = view.refresh();
  await view.notified();
  blocked.reject(new Error("Temporary fixture read failure"));
  assert.equal(await manual, false);
  await setImmediate();
  assert.equal(reads, 2);
  assert.equal(view.getSnapshot().error, "");
  assert.equal(view.getSnapshot().executions[0]?.attempt.state, "interrupted");
});

test("closing the old project discards both the delayed history and its follow-up", async () => {
  const blocked = deferred<unknown>();
  let oldReads = 0;
  const old = session(async () => {
    oldReads++;
    return blocked.promise;
  });
  const delayed = old.notified();
  await old.notified();
  old.cancel();
  const closed = old.getSnapshot();

  const current = execution("failed");
  current.attempt.projectId = "other";
  const next = session(
    async (method, scope) => {
      assert.equal(method, "objectTask.attempts");
      assert.deepEqual(scope, { projectId: "other", runId: "run-hero" });
      return [current];
    },
    undefined,
    "other",
  );
  await next.refresh();
  blocked.resolve([execution("awaitingGate")]);
  await delayed;
  await setImmediate();
  assert.equal(oldReads, 1);
  assert.equal(old.getSnapshot(), closed);
  assert.equal(next.getSnapshot().executions[0]?.attempt.projectId, "other");
});

test("passive changes cannot overtake an interruption or replace its exact receipt", async () => {
  const blocked = deferred<unknown>();
  const oldRead = deferred<unknown>();
  const writes: unknown[] = [];
  let reads = 0;
  let workspaceReads = 0;
  const view = session(
    async (method, input) => {
      if (method === "objectTask.attempts") {
        reads++;
        return reads === 2 ? oldRead.promise : [execution()];
      }
      assert.equal(method, "objectTask.interrupt");
      writes.push(input);
      return writes.length === 1 ? blocked.promise : interruptReceipt(input);
    },
    async () => {
      workspaceReads++;
      return true;
    },
  );
  await view.refresh();
  const refreshing = view.refresh();
  await view.notified();
  const submissions: ReturnType<typeof view.interrupt>[] = [];
  const unsubscribe = view.subscribe(() => {
    if (view.getSnapshot().phase === "ready") {
      unsubscribe();
      submissions.push(view.interrupt("attempt-1"));
    }
  });
  oldRead.resolve([execution()]);
  await refreshing;
  const [first] = submissions;
  assert.ok(first);
  await view.notified();
  blocked.reject(new Error("Reply lost"));
  assert.equal(await first, null);
  await setImmediate();
  assert.equal(reads, 2);
  assert.equal(view.getSnapshot().retryAvailable, true);
  const receipt = await view.interrupt();
  assert.ok(receipt);
  assert.deepEqual(writes, [receipt.request, receipt.request]);
  await view.notified();
  assert.equal(reads, 2);
  assert.equal(workspaceReads, 1);
  assert.deepEqual(view.getSnapshot().receipt, receipt);
  assert.equal(await view.refresh(true), true);
  assert.equal(reads, 3, "explicit file-list refresh is still available");
  assert.deepEqual(view.getSnapshot().receipt, receipt);
});
