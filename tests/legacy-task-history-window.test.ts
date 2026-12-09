import assert from "node:assert/strict";
import test from "node:test";
import type { TaskEvent } from "../src/shared/types";
import {
  LegacyTaskHistory,
  taskHistoryInput,
  type TaskHistoryResponse,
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

test("the renderer retains identical native history and trims exactly the dropped window oldest", async () => {
  const initial = Array.from({ length: 500 }, (_, i) => event(String(i)));
  const later = [event("500"), event("501")];
  const replies: TaskHistoryResponse[] = [
    { cursor: "origin", retained: 0, events: initial },
    { cursor: "origin", retained: 500, events: [] },
    { cursor: "appended", retained: 498, events: later },
    { cursor: "appended", retained: 500, events: [] },
    { cursor: "new-source", retained: 0, events: [event("replacement")] },
  ];
  const cursors: (string | null)[] = [];
  const history = new LegacyTaskHistory(async (cursor) => {
    cursors.push(cursor);
    return replies.shift()!;
  });
  let updates = 0;
  history.subscribe(() => updates++);
  await history.observe(active);
  const initialSnapshot = history.getSnapshot();
  await history.poll();
  assert.strictEqual(history.getSnapshot(), initialSnapshot);
  assert.equal(updates, 1);
  await history.poll();
  const appended = history.getSnapshot();
  assert.equal(updates, 2);
  assert.deepEqual(appended.events, initial.slice(2).concat(later));
  await history.poll();
  assert.strictEqual(history.getSnapshot(), appended);
  await history.poll();
  assert.equal(updates, 3);
  assert.deepEqual(history.getSnapshot().events, [event("replacement")]);
  assert.deepEqual(cursors, [null, "origin", "origin", "appended", "appended"]);
});

test("malformed native windows and offline reads never replace history; reconnect requests a full snapshot", async () => {
  const replies = [
    { cursor: "previous", retained: 0, events: [event("valid")] },
    { cursor: "invalid", retained: 2, events: [event("bad delta")] },
    { cursor: "retry", retained: 0, events: [event("valid")] },
  ];
  const cursors: (string | null)[] = [];
  const history = new LegacyTaskHistory(async (cursor) => {
    cursors.push(cursor);
    const reply = replies.shift();
    if (!reply) throw new Error("offline");
    return reply;
  });
  await history.observe(active);
  const events = history.getSnapshot().events;
  await history.poll();
  assert.deepEqual(history.getSnapshot(), { events, failed: true });
  assert.strictEqual(history.getSnapshot().events, events);
  await history.reconnect();
  assert.deepEqual(history.getSnapshot(), { events, failed: false });
  assert.strictEqual(history.getSnapshot().events, events);
  await history.poll();
  assert.deepEqual(history.getSnapshot(), { events, failed: true });
  assert.deepEqual(cursors, [null, "previous", null, "retry"]);
});

test("a late earlier snapshot cannot advance the cursor after foreground reconnect", async () => {
  const requests: {
    cursor: string | null;
    resolve: (value: TaskHistoryResponse) => void;
  }[] = [];
  const history = new LegacyTaskHistory(
    (cursor) => new Promise((resolve) => requests.push({ cursor, resolve })),
  );
  const initial = history.observe(active);
  requests[0]!.resolve({ cursor: "a", retained: 0, events: [event("a")] });
  await initial;
  const old = history.poll();
  await history.observe({ ...active, visible: false });
  const current = history.observe(active);
  requests[2]!.resolve({ cursor: "c", retained: 1, events: [event("c")] });
  await current;
  requests[1]!.resolve({ cursor: "b", retained: 1, events: [event("b")] });
  await old;
  const next = history.poll();
  assert.equal(requests[3]!.cursor, "c");
  requests[3]!.resolve({ cursor: "d", retained: 2, events: [event("d")] });
  await next;
  assert.deepEqual(history.getSnapshot().events, ["a", "c", "d"].map(event));
});

test("only native IPC opts in, while existing array-only backends still work", async () => {
  assert.deepEqual(taskHistoryInput("id", "project", false, "unknown"), {
    id: "id",
  });
  assert.deepEqual(taskHistoryInput("id", "project", true, null), {
    id: "id",
    projectId: "project",
    historyCursor: null,
  });
  assert.deepEqual(taskHistoryInput("id", "project", true, "origin"), {
    id: "id",
    projectId: "project",
    historyCursor: "origin",
  });
  const cursors: (string | null)[] = [];
  const history = new LegacyTaskHistory(async (cursor) => {
    cursors.push(cursor);
    return [event(`old response ${cursors.length}`)];
  });
  await history.observe(active);
  await history.poll();
  assert.deepEqual(cursors, [null, null]);
  assert.deepEqual(history.getSnapshot().events, [event("old response 2")]);
});
