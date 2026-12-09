import assert from "node:assert/strict";
import test from "node:test";
import { createNativeChangeFeed } from "../src/ui/native-change-feed";

function fixture() {
  const nativeListeners = new Set<() => void>();
  const pending = new Map<number, { at: number; work: () => void }>();
  let now = 0;
  let nextTimer = 0;
  let registrations = 0;
  let removals = 0;
  const errors: unknown[] = [];
  const subscribe = createNativeChangeFeed(
    (listener) => {
      registrations++;
      nativeListeners.add(listener);
      return () => {
        removals++;
        nativeListeners.delete(listener);
      };
    },
    (work, delay) => {
      const id = nextTimer++;
      pending.set(id, { at: now + delay, work });
      return () => pending.delete(id);
    },
    (error) => errors.push(error),
  );
  return {
    subscribe,
    emit: () => [...nativeListeners].forEach((listener) => listener()),
    currentListener: () => [...nativeListeners][0],
    currentBatch: () => [...pending.values()][0]?.work,
    advance: (target: number) => {
      for (const [id, timer] of pending) {
        if (timer.at > target) continue;
        pending.delete(id);
        now = timer.at;
        timer.work();
      }
      now = target;
    },
    registrations: () => registrations,
    removals: () => removals,
    errors,
  };
}

test("four creation views read 20 rather than 240 snapshots in a 60-event stream", () => {
  const f = fixture();
  const observed = Array.from({ length: 4 }, () => [] as number[]);
  let current = 0;
  let unbatched = 0;
  const previous = observed.map(() => () => unbatched++);
  for (const view of observed) f.subscribe(() => view.push(current));
  assert.equal(f.registrations(), 1);
  for (let event = 0; event < 60; event++) {
    f.advance(event * 10);
    current++;
    // The former bridge delivered each native event to every view callback.
    previous.forEach((listener) => listener());
    f.emit();
  }
  f.advance(600);
  for (const view of observed) assert.deepEqual(view, [12, 24, 36, 48, 60]);
  assert.equal(unbatched, 240);
  assert.equal(observed.flat().length, 20);
  f.advance(1200);
  assert.equal(observed.flat().length, 20);
});

test("a departing view is not refreshed and the final unsubscribe detaches the feed", () => {
  const f = fixture();
  let first = 0;
  let second = 0;
  const stopFirst = f.subscribe(() => first++);
  const stopSecond = f.subscribe(() => second++);
  f.emit();
  stopFirst();
  f.advance(120);
  assert.deepEqual([first, second], [0, 1]);
  f.emit();
  const staleListener = f.currentListener();
  const staleBatch = f.currentBatch();
  stopSecond();
  stopSecond();
  assert.equal(f.removals(), 1);
  const stopNew = f.subscribe(() => first++);
  staleListener?.();
  staleBatch?.();
  f.advance(360);
  assert.deepEqual([first, second], [0, 1]);
  f.emit();
  f.advance(480);
  assert.equal(first, 1);
  stopNew();
  assert.equal(f.registrations(), 2);
  assert.equal(f.removals(), 2);
});

test("one subscriber failure doesn't prevent the other views from updating", () => {
  const f = fixture();
  const failure = new Error("creation view failed");
  let refreshed = 0;
  f.subscribe(() => {
    throw failure;
  });
  f.subscribe(() => refreshed++);
  f.emit();
  f.advance(120);
  assert.deepEqual(f.errors, [failure]);
  assert.equal(refreshed, 1);
});
