import assert from "node:assert/strict";
import test from "node:test";
import {
  AppStateRefresh,
  AppStateRefreshCancelled,
} from "../src/ui/app-state-refresh";

function fixture(publish?: (value: number) => false | void) {
  const reads: {
    resolve: (value: number) => void;
    reject: (error: unknown) => void;
  }[] = [];
  const published: number[] = [];
  const notices: unknown[] = [];
  const state = new AppStateRefresh<number>(
    () =>
      new Promise((resolve, reject) => {
        reads.push({ resolve, reject });
      }),
    (value) => {
      if (publish?.(value) === false) return false;
      published.push(value);
    },
    (error) => notices.push(error),
  );
  return { reads, published, notices, state };
}
const drain = () => new Promise<void>((resolve) => setImmediate(resolve));

test("background bursts keep one in-flight read and one useful tail", async () => {
  const f = fixture();
  f.state.invalidate();
  for (let i = 0; i < 10; i++) f.state.invalidate();
  assert.equal(f.reads.length, 1);
  f.reads[0]!.resolve(1);
  await drain();
  assert.deepEqual(f.published, [1]);
  assert.equal(f.reads.length, 2);
  for (let i = 0; i < 10; i++) f.state.invalidate();
  f.reads[1]!.resolve(2);
  await drain();
  assert.deepEqual(f.published, [1, 2]);
  assert.equal(f.reads.length, 3);
  f.reads[2]!.resolve(3);
  await drain();
  assert.deepEqual(f.published, [1, 2, 3]);
  assert.equal(f.reads.length, 3, "an idle viewport does not poll");
});

test("manual refresh waits for a read started after its call, never the overlapping background read", async () => {
  const f = fixture();
  f.state.invalidate();
  let requested = false;
  const manual = f.state.refresh().then(() => (requested = true));
  for (let i = 0; i < 10; i++) f.state.invalidate();
  assert.equal(f.reads.length, 1);
  f.reads[0]!.resolve(1);
  await drain();
  assert.equal(requested, false);
  assert.deepEqual(f.published, []);
  assert.equal(f.reads.length, 2);
  f.reads[1]!.resolve(2);
  await manual;
  assert.deepEqual(f.published, [2]);
  assert.equal(f.reads.length, 2);
});

test("multiple explicit requests share only a fresh tail and carry prior waiters", async () => {
  const f = fixture();
  let complete = 0;
  const first = f.state.refresh().then(() => complete++);
  const second = f.state.refresh().then(() => complete++);
  const third = f.state.refresh().then(() => complete++);
  f.reads[0]!.resolve(1);
  await drain();
  assert.equal(complete, 0);
  assert.equal(f.reads.length, 2);
  f.reads[1]!.resolve(2);
  await Promise.all([first, second, third]);
  assert.equal(complete, 3);
  assert.deepEqual(f.published, [2]);
});

test("a newest explicit failure is returned to callers without a duplicate background error", async () => {
  const f = fixture();
  f.state.invalidate();
  const request = f.state.refresh();
  const failed = assert.rejects(request, /not yet available/);
  f.state.invalidate();
  f.reads[0]!.reject(new Error("superseded failure"));
  await drain();
  assert.equal(f.reads.length, 2);
  f.reads[1]!.reject(new Error("not yet available"));
  await failed;
  assert.deepEqual(f.notices, []);
  f.state.invalidate();
  f.reads[2]!.resolve(3);
  await drain();
  assert.deepEqual(f.published, [3]);
});

test("a current background error reports once and keeps draining newer queued invalidation", async () => {
  const f = fixture();
  f.state.invalidate();
  f.state.invalidate();
  f.state.invalidate();
  const error = new Error("IPC disconnected");
  f.reads[0]!.reject(error);
  await drain();
  assert.deepEqual(f.notices, [error]);
  assert.equal(f.reads.length, 2);
  f.reads[1]!.resolve(2);
  await drain();
  assert.deepEqual(f.published, [2]);
});

test("a snapshot incompatible with newer user intent cannot land; the waiter follows the recheck", async () => {
  const f = fixture((value) => (value === 1 ? false : undefined));
  let settled = false;
  const explicit = f.state.refresh().then(() => (settled = true));
  f.reads[0]!.resolve(1);
  await drain();
  assert.equal(settled, false);
  assert.deepEqual(f.published, []);
  assert.equal(f.reads.length, 2);
  f.reads[1]!.resolve(2);
  await explicit;
  assert.deepEqual(f.published, [2]);
});

test("closing cannot publish old state, start its pending tail, or leave manual waiters hanging", async () => {
  const f = fixture();
  const active = assert.rejects(f.state.refresh(), AppStateRefreshCancelled);
  const queued = assert.rejects(f.state.refresh(), AppStateRefreshCancelled);
  f.state.invalidate();
  f.state.close();
  f.reads[0]!.resolve(1);
  await Promise.all([active, queued]);
  await drain();
  f.state.invalidate();
  await assert.rejects(f.state.refresh(), AppStateRefreshCancelled);
  assert.deepEqual(f.published, []);
  assert.deepEqual(f.notices, []);
  assert.equal(f.reads.length, 1);
});
