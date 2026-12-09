import assert from "node:assert/strict";
import test from "node:test";
import type { TaskEvent } from "../src/shared/types";
import {
  LegacyTaskHistory,
  type TaskHistoryResponse,
} from "../src/ui/legacy-task-history";

const displayed = {
  visible: true,
  showHistory: true,
  running: true,
  revision: "running:1",
};

const event = (text: string): TaskEvent => ({
  kind: "assistant",
  text,
  time: "2026-12-09T00:00:00Z",
});

test("asset conversation can finish behind a hidden pane and catch up once using the saved native cursor", async () => {
  const requests: {
    cursor: string | null;
    resolve: (value: TaskHistoryResponse) => void;
    reject: (error: Error) => void;
  }[] = [];
  const history = new LegacyTaskHistory(
    (cursor) =>
      new Promise((resolve, reject) =>
        requests.push({ cursor, resolve, reject }),
      ),
  );
  const hidden = { ...displayed, visible: false };
  await history.observe(hidden);
  await history.poll();
  await history.reconnect();
  assert.equal(requests.length, 0);

  const first = history.observe(displayed);
  assert.equal(requests[0]?.cursor, null);
  requests[0]!.resolve({
    cursor: "seen",
    retained: 0,
    events: [event("seen")],
  });
  await first;
  const seen = history.getSnapshot();
  const stillRunning = history.poll();
  assert.equal(requests[1]?.cursor, "seen");

  await history.observe(hidden);
  const finished = { ...hidden, running: false, revision: "completed:2" };
  await history.observe(finished);
  await history.poll();
  await history.reconnect();
  assert.equal(requests.length, 2);
  assert.strictEqual(history.getSnapshot(), seen);

  const catchUp = history.observe({ ...finished, visible: true });
  assert.equal(requests[2]?.cursor, "seen");
  requests[2]!.resolve({
    cursor: "final",
    retained: 1,
    events: [event("final output")],
  });
  await catchUp;
  // A late transport failure from the old running pane must not discard the
  // displayed output, invalidate its cursor, or request another read.
  requests[1]!.reject(new Error("old window transport failed"));
  await stillRunning;
  await history.observe({ ...finished, visible: true });
  await history.reconnect();
  assert.equal(requests.length, 3);
  assert.equal(history.getSnapshot().failed, false);
  assert.deepEqual(history.getSnapshot().events, [
    event("seen"),
    event("final output"),
  ]);
  const explicit = history.retry();
  assert.equal(requests[3]?.cursor, "final");
  requests[3]!.resolve({ cursor: "final", retained: 2, events: [] });
  await explicit;
});
