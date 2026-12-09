import assert from "node:assert/strict";
import test from "node:test";
import type { TaskEvent } from "../src/shared/types";
import {
  LegacyTaskHistory,
  tabReadsTaskHistory,
  taskHistoryIntervalMs,
} from "../src/ui/legacy-task-history";

const active = {
  visible: true,
  running: true,
  showHistory: true,
  revision: "running:1",
};

function event(text: string): TaskEvent {
  return { kind: "assistant", time: "2026-12-09T05:10:00Z", text };
}

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((yes) => {
    resolve = yes;
  });
  return { promise, resolve };
}

test("a hidden 30-second running history skips all twenty periodic reads and catches up on return", async () => {
  let calls = 0;
  let log = [event("Before switching windows")];
  const history = new LegacyTaskHistory(async () => {
    calls++;
    return structuredClone(log);
  });
  await history.observe(active);
  const current = history.getSnapshot();
  await history.observe({ ...active, visible: false });
  log = [...log, event("Finished the first stage while hidden")];
  let priorPolls = 0;
  for (let time = 0; time < 30_000; time += taskHistoryIntervalMs) {
    priorPolls++;
    await history.poll();
  }
  assert.equal(priorPolls, 20);
  assert.equal(calls, 1);
  assert.strictEqual(history.getSnapshot(), current);
  await history.observe(active);
  assert.equal(calls, 2);
  assert.deepEqual(history.getSnapshot().events, log);
});

test("visible running progress still reads when the current tab does not render history", async () => {
  let calls = 0;
  let log = [event("Starting")];
  const history = new LegacyTaskHistory(async () => {
    calls++;
    return structuredClone(log);
  });
  const showHistory = tabReadsTaskHistory("文件", false);
  assert.equal(showHistory, false);
  await history.observe({ ...active, showHistory });
  const current = history.getSnapshot();
  let updates = 0;
  history.subscribe(() => updates++);
  for (let count = 0; count < 20; count++) await history.poll();
  assert.equal(calls, 21); // Live reads retain the original cadence.
  assert.equal(updates, 0); // Rather than replacing identical arrays twenty times.
  assert.strictEqual(history.getSnapshot(), current);
  log = [event("New content at the same timestamp and length")];
  await history.poll();
  assert.equal(updates, 1);
  assert.deepEqual(history.getSnapshot().events, log);
});

test("when a task ends, only an open history tab fetches the final record", async () => {
  let calls = 0;
  const history = new LegacyTaskHistory(async () => [event(String(++calls))]);
  assert.equal(tabReadsTaskHistory("对话", true), false);
  assert.equal(tabReadsTaskHistory("执行记录", true), true);
  await history.observe(active);
  // There is a final read when the user is still watching the history.
  await history.observe({ ...active, running: false, revision: "completed:2" });
  assert.equal(calls, 2);
  await history.observe({ ...active, running: false, showHistory: false });
  await history.poll();
  await history.observe({
    ...active,
    running: false,
    showHistory: false,
    revision: "completed:3",
  });
  assert.equal(calls, 2);
  // Going back to the log triggers a read even though it has no timer.
  await history.observe({ ...active, running: false, revision: "completed:3" });
  assert.equal(calls, 3);
});

test("returning to the foreground supersedes a stalled read and ignores its late result", async () => {
  const replies: ReturnType<typeof deferred<TaskEvent[]>>[] = [];
  const history = new LegacyTaskHistory(() => {
    const reply = deferred<TaskEvent[]>();
    replies.push(reply);
    return reply.promise;
  });
  const first = history.observe(active);
  await history.poll(); // Prevent concurrent periodic reads in one context.
  assert.equal(replies.length, 1);
  await history.observe({ ...active, visible: false });
  const latest = history.observe(active);
  assert.equal(replies.length, 2);
  replies[1]!.resolve([event("Latest")]);
  await latest;
  const current = history.getSnapshot();
  replies[0]!.resolve([event("Old response")]);
  await first;
  assert.strictEqual(history.getSnapshot(), current);
  assert.deepEqual(current.events, [event("Latest")]);
  history.close();
  await history.poll();
  assert.equal(replies.length, 2);
});

test("a failed non-running read can recover immediately on connection return or explicit retry", async () => {
  let calls = 0;
  let failing = true;
  const log = [event("Saved output")];
  const history = new LegacyTaskHistory(async () => {
    calls++;
    if (failing) throw new Error("offline");
    return structuredClone(log);
  });
  await history.observe({ ...active, running: false });
  assert.equal(history.getSnapshot().failed, true);
  failing = false;
  await history.reconnect();
  assert.equal(calls, 2);
  const current = history.getSnapshot();
  assert.deepEqual(current, { events: log, failed: false });
  await history.reconnect(); // Re-focusing a healthy static conversation is free.
  assert.equal(calls, 2);
  failing = true;
  await history.retry();
  assert.equal(history.getSnapshot().failed, true);
  assert.strictEqual(history.getSnapshot().events, current.events);
  failing = false;
  await history.retry();
  assert.equal(history.getSnapshot().failed, false);
  assert.strictEqual(history.getSnapshot().events, current.events);
});
