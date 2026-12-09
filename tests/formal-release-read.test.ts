import assert from "node:assert/strict";
import test from "node:test";
import {
  exactReleaseCheck,
  FormalReleaseReader,
  lastReleaseCheck,
} from "../src/ui/validation/formal-release-read";
import type { ReleaseCheck } from "../src/ui/validation/types";

const current: ReleaseCheck = {
  id: "candidate-linux",
  projectId: "fixture-project",
  preset: "Linux Stable",
  snapshotId: "frozen-snapshot",
  scopeId: "exact-scope",
  ready: true,
  visualRequired: true,
  policyVersion: "fixture",
  runIds: [],
  createdAt: "2026-01-01T00:00:00Z",
  missing: [],
  excluded: [],
};
const settle = () => new Promise<void>((resolve) => setImmediate(resolve));
const exact = (value: unknown) =>
  exactReleaseCheck(value, current.projectId, current.id);

function fixture() {
  const calls: {
    method: string;
    input: unknown;
    resolve: (value: unknown) => void;
    reject: (error: unknown) => void;
  }[] = [];
  const planned: { run: () => void; delay: number; stopped: boolean }[] = [];
  let event: (() => void) | undefined;
  const reader = new FormalReleaseReader(
    current.projectId,
    current.id,
    (method, input) =>
      new Promise((resolve, reject) =>
        calls.push({ method, input, resolve, reject }),
      ),
    (run, delay) => {
      const timer = { run, delay, stopped: false };
      planned.push(timer);
      return () => (timer.stopped = true);
    },
  );
  return {
    reader,
    calls,
    planned,
    connect: () =>
      reader.connect((listener) => {
        event = listener;
        return () => (event = undefined);
      }),
    emit: () => event?.(),
  };
}

test("candidate receipt validates binding, exact preset and integral scope", () => {
  assert.strictEqual(exact(current), current);
  for (const abandoned of [
    null,
    { ...current, projectId: "foreign" },
    { ...current, id: "other" },
    { ...current, snapshotId: "" },
    { ...current, scopeId: " " },
    { ...current, preset: "" },
    { ...current, ready: "true" },
  ])
    assert.throws(() => exact(abandoned), /正式候选.*不一致/);
  assert.throws(
    () => exact({ ...current, integrityError: "frozen proof unavailable" }),
    /frozen proof unavailable/,
  );
});

test("failed renewal keeps exact last receipt as history only and can recover", async () => {
  const f = fixture();
  const stop = f.connect();
  assert.equal(f.reader.getSnapshot().kind, "reading");
  assert.equal(lastReleaseCheck(f.reader.getSnapshot()), undefined);
  assert.deepEqual(f.calls[0]?.input, {
    projectId: current.projectId,
    releaseCheckId: current.id,
  });
  f.calls[0]!.resolve(current);
  await settle();
  assert.equal(f.reader.getSnapshot().kind, "ready");
  f.reader.refresh();
  assert.equal(f.reader.getSnapshot().kind, "reading");
  assert.strictEqual(lastReleaseCheck(f.reader.getSnapshot()), current);
  f.calls[1]!.reject(new Error("not available"));
  await settle();
  assert.deepEqual(f.reader.getSnapshot(), {
    kind: "error",
    message: "not available",
    last: current,
  });
  f.reader.refresh();
  f.calls[2]!.resolve(current);
  await settle();
  assert.deepEqual(f.reader.getSnapshot(), { kind: "ready", check: current });
  stop();
});

test("explicit refresh supersedes an in-flight response before any authorization", async () => {
  const f = fixture();
  const stop = f.connect();
  f.reader.refresh();
  f.reader.refresh();
  assert.equal(f.calls.length, 1);
  f.calls[0]!.resolve(current);
  await settle();
  assert.equal(lastReleaseCheck(f.reader.getSnapshot()), undefined);
  assert.equal(f.reader.getSnapshot().kind, "reading");
  assert.equal(f.calls.length, 2);
  f.calls[1]!.resolve({ ...current, ready: false });
  await settle();
  assert.equal(lastReleaseCheck(f.reader.getSnapshot())?.ready, false);
  stop();
});

test("wrong candidate data never becomes the remembered checked preset", async () => {
  const f = fixture();
  const stop = f.connect();
  f.calls[0]!.resolve({ ...current, id: "older", preset: "Windows Dev" });
  await settle();
  assert.equal(f.reader.getSnapshot().kind, "error");
  assert.equal(lastReleaseCheck(f.reader.getSnapshot()), undefined);
  stop();
});

test("pending diagnostics and notifications update only while connected", async () => {
  const f = fixture();
  const stop = f.connect();
  const run = {
    runId: "fixture-run",
    kind: "code",
    flowId: null,
    status: "running",
    phase: "running",
    verdict: "unset",
    passed: false,
  };
  f.calls[0]!.resolve({ ...current, ready: false, items: [run] });
  await settle();
  assert.equal(f.planned[0]?.delay, 2000);
  f.emit();
  assert.equal(f.planned[0]?.stopped, true);
  assert.equal(f.planned[1]?.delay, 500);
  f.planned[1]!.run();
  assert.equal(f.calls.length, 2);
  stop();
  const restart = f.connect();
  f.calls[1]!.resolve(current);
  await settle();
  assert.equal(f.reader.getSnapshot().kind, "reading");
  f.calls[2]!.resolve({ ...current, ready: false });
  await settle();
  assert.equal(lastReleaseCheck(f.reader.getSnapshot())?.ready, false);
  restart();
});
