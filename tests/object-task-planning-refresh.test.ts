import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { watchPlanningState } from "../src/ui/object-tasks/object-task-planning-refresh";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (error: unknown) => void;
  const promise = new Promise<T>((yes, no) => {
    resolve = yes;
    reject = no;
  });
  return { promise, resolve, reject };
}

async function flush() {
  for (let i = 0; i < 8; i++) await Promise.resolve();
}

function fixture(
  status: "running" | "awaitingInput",
  bridge: "ready" | "pending" | "missing" | "rejects" = "ready",
) {
  let clock = 0;
  let readingAllowed = true;
  const intervals = new Set<{
    at: number;
    period: number;
    fire: () => void;
  }>();
  const installation = deferred<() => void>();
  let detachCount = 0;
  let scopedListener: ((projectId: string) => void) | null = null;
  const calls: number[] = [];
  let next: Promise<void> | undefined;
  const stopListening = () => {
    detachCount++;
    scopedListener = null;
  };
  const watch = watchPlanningState({
    projectId: "selected-project",
    status,
    subscribe:
      bridge === "missing"
        ? undefined
        : (projectId, notify) => {
            if (bridge === "rejects")
              return Promise.reject(Error("native listener unavailable"));
            scopedListener = (delivered) => {
              if (delivered === projectId) notify();
            };
            return bridge === "pending"
              ? installation.promise
              : Promise.resolve(stopListening);
          },
    every: (fire, period) => {
      const timer = { at: clock + period, period, fire };
      intervals.add(timer);
      return () => intervals.delete(timer);
    },
    read: async () => {
      calls.push(clock);
      const now = next;
      next = undefined;
      await now;
    },
    canRead: () => readingAllowed,
  });
  return {
    calls,
    watch,
    intervalCount: () => intervals.size,
    installed: () => installation.resolve(stopListening),
    failedInstall: () => installation.reject(Error("listener refused")),
    detachCount: () => detachCount,
    holdMutations: (hold: boolean) => {
      readingAllowed = !hold;
      watch.settled();
    },
    blockRead: () => {
      const nextRead = deferred<void>();
      next = nextRead.promise;
      return nextRead;
    },
    emit: (projectId = "selected-project") => scopedListener?.(projectId),
    advance: async (end: number) => {
      await flush();
      for (;;) {
        const timer = [...intervals].sort(
          (left, right) => left.at - right.at,
        )[0];
        if (!timer || timer.at > end) break;
        clock = timer.at;
        timer.at += timer.period;
        timer.fire();
        await flush();
      }
      clock = end;
    },
  };
}

test("only confirmed native registration slows polling; missing or rejected bridges keep 1.2s", async () => {
  for (const bridge of ["missing", "rejects", "pending"] as const) {
    const f = fixture("running", bridge);
    await f.advance(3600);
    assert.deepEqual(f.calls, [1200, 2400, 3600]);
    if (bridge === "pending") {
      f.failedInstall();
      await f.advance(7200);
      assert.deepEqual(f.calls, [1200, 2400, 3600, 4800, 6000, 7200]);
    }
    f.watch.close();
    assert.equal(f.intervalCount(), 0);
  }
  const f = fixture("running", "pending");
  await f.advance(2500);
  f.installed();
  await f.advance(10500);
  assert.deepEqual(f.calls, [1200, 2400, 2500, 10500]);
  f.watch.close();
  assert.equal(f.detachCount(), 1);
});

test("watchdogs recover lost events within 8 or 15 seconds and ignore foreign-project storms", async () => {
  for (const [status, cadence] of [
    ["running", 8000],
    ["awaitingInput", 15000],
  ] as const) {
    const f = fixture(status);
    await f.advance(0);
    assert.deepEqual(
      f.calls,
      [0],
      "confirm listener installs before slowing polling",
    );
    for (let now = 10; now < cadence * 2; now += 10) {
      await f.advance(now);
      f.emit("other-project");
    }
    await f.advance(cadence * 2);
    assert.deepEqual(f.calls, [0, cadence, cadence * 2]);
    // One project change or a focus return bypasses the watchdog delay.
    await f.advance(cadence * 2 + 3);
    f.emit();
    await flush();
    f.watch.invalidate();
    await flush();
    assert.deepEqual(f.calls, [
      0,
      cadence,
      cadence * 2,
      cadence * 2 + 3,
      cadence * 2 + 3,
    ]);
    f.watch.close();
  }
});

test("invalidation during a read or mutation gets one follow-up and failure never stops the watchdog", async () => {
  const f = fixture("running");
  await f.advance(0);
  const oldRead = f.blockRead();
  await f.advance(25);
  f.emit();
  await f.advance(50);
  for (let i = 0; i < 50; i++) f.emit();
  assert.deepEqual(f.calls, [0, 25]);
  oldRead.resolve();
  await flush();
  assert.deepEqual(f.calls, [0, 25, 50]);

  await f.advance(75);
  f.holdMutations(true);
  f.emit();
  f.watch.invalidate();
  await flush();
  assert.deepEqual(f.calls, [0, 25, 50]);
  f.holdMutations(false);
  await flush();
  assert.deepEqual(f.calls, [0, 25, 50, 75]);

  const broken = f.blockRead();
  await f.advance(125);
  f.emit();
  broken.reject(Error("synthetic read failure"));
  await f.advance(8000);
  assert.deepEqual(f.calls, [0, 25, 50, 75, 125, 8000]);
  f.watch.close();
});

test("unmount clears timers and pending reads, even when registration completes afterwards", async () => {
  const f = fixture("awaitingInput", "pending");
  await f.advance(10);
  f.holdMutations(true);
  f.emit();
  f.watch.close();
  f.installed();
  f.holdMutations(false);
  await f.advance(60000);
  assert.deepEqual(f.calls, []);
  assert.equal(f.intervalCount(), 0);
  assert.equal(f.detachCount(), 1);
  f.watch.close();
  assert.equal(f.detachCount(), 1);
});

test("native bridge listens only to the dedicated planning event and exact project", async () => {
  const event = "beaver:planning-changed";
  const subscribed = new Map<string, (message: { payload: unknown }) => void>();
  const savedWindow = Object.getOwnPropertyDescriptor(globalThis, "window");
  const savedDocument = Object.getOwnPropertyDescriptor(globalThis, "document");
  const install = deferred<void>();
  const win = {
    beaver: undefined as Window["beaver"] | undefined,
    __TAURI__: {
      core: { invoke: () => Promise.resolve(null) },
      event: {
        listen: async (
          name: string,
          listener: (message: { payload: unknown }) => void,
        ) => {
          await install.promise;
          subscribed.set(name, listener);
          return () => subscribed.delete(name);
        },
      },
    },
  };
  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: win,
  });
  Object.defineProperty(globalThis, "document", {
    configurable: true,
    value: { addEventListener: () => undefined },
  });
  try {
    await import("../src/ui/native-bridge");
    assert.ok(win.beaver?.onPlanningChange);
    let reads = 0;
    const opening = win.beaver.onPlanningChange("p", () => reads++);
    assert.deepEqual([...subscribed.keys()], []);
    install.resolve();
    const unsubscribe = await opening;
    assert.deepEqual([...subscribed.keys()], [event]);
    for (let i = 0; i < 100; i++) {
      subscribed.get("beaver:changed")?.({ payload: { projectId: "p" } });
      subscribed.get(event)?.({ payload: { projectId: "another" } });
    }
    subscribed.get(event)?.({ payload: null });
    assert.equal(reads, 0);
    subscribed.get(event)?.({ payload: { projectId: "p" } });
    assert.equal(reads, 1);
    unsubscribe();
    assert.deepEqual([...subscribed.keys()], []);
    const source = readFileSync("native/desktop/src/shell.rs", "utf8");
    assert.match(
      source,
      /object_task_planning_runtime::start[\s\S]*?emit\(\s*"beaver:planning-changed",\s*json!\(\{"projectId": project_id\}\)/,
    );
  } finally {
    for (const [key, saved] of [
      ["window", savedWindow],
      ["document", savedDocument],
    ] as const) {
      if (saved) Object.defineProperty(globalThis, key, saved);
      else Reflect.deleteProperty(globalThis, key);
    }
  }
});
