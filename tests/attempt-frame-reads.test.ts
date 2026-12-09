import assert from "node:assert/strict";
import test from "node:test";
import { AttemptFrameReads } from "../src/ui/object-tasks/AttemptFramePicker";
import type { SavedPreviewFrame } from "../src/ui/object-preview/saved-preview-frames";
import type { PreviewFrameReference } from "../src/shared/object-publication";
import { deferred } from "./fixtures/object-attempts";

const scope = { projectId: "p", sourceRunId: "run", attemptId: "attempt" };
const reference = (n: number): PreviewFrameReference => ({
  runId: "preview",
  frameId: "frame-" + n,
});
const frame = (n: number, source = scope): SavedPreviewFrame => {
  const ref = reference(n);
  const sha256 = "a".repeat(64);
  return {
    id: ref.frameId,
    projectId: source.projectId,
    runId: ref.runId,
    snapshotId: "snapshot",
    savedAt: String(n),
    frame: {
      sessionId: "live",
      sequence: n,
      revision: n,
      frozen: true,
      width: 640,
      height: 360,
      sha256,
      dataUrl: "data:image/png;base64," + "Ab".repeat(4096),
      engine: "4.4",
      camera: {
        transform: Array.from({ length: 4 }, () => [0, 0, 0]),
        projection: Array.from({ length: 4 }, () => [0, 0, 0, 0]),
        near: 0.1,
        far: 20,
        mode: 0,
      },
    },
    source: {
      runId: ref.runId,
      sourceDigest: "source",
      projectConfig: "fixture",
      target: {
        projectId: source.projectId,
        runId: source.sourceRunId,
        attemptId: source.attemptId,
        checkpoint: "output",
        path: "synthetic.tscn",
        sha256: "b".repeat(64),
      },
    },
    selection: {
      kind: "image-regions",
      sequence: n,
      sha256,
      prompt: "saved",
      coordinateSpace: "normalized-image",
      hitCapability: "unavailable",
      regions: [
        { x: 0.1, y: 0.1, width: 0.2, height: 0.2, prompt: "note " + n },
      ],
    },
  };
};

test("recent bytes collapse to metadata and selecting six frames does not reload or reorder the list", async () => {
  const source = Array.from({ length: 8 }, (_, i) => frame(i + 1));
  const sent: (PreviewFrameReference | undefined)[] = [];
  const reads = new AttemptFrameReads(scope, async (ref) => {
    sent.push(ref);
    return ref ? source.filter((item) => item.id === ref.frameId) : source;
  });
  await reads.readRecent(0);
  const initial = reads.getSnapshot().recent;
  assert(initial?.phase === "ready");
  assert.deepEqual(
    initial.value.map((item) => item.reference.frameId),
    source.map((item) => item.id),
  );
  assert.equal(JSON.stringify(initial).includes("data:image"), false);
  assert.equal(JSON.stringify(initial).includes("保存意见"), false);
  assert.equal(reads.getSnapshot().exact, undefined);
  for (let n = 2; n <= 7; n++) {
    await reads.readExact(0, reference(n));
    const current = reads.getSnapshot();
    assert.equal(current.recent, initial);
    assert(current.exact?.phase === "ready");
    assert.deepEqual(current.exact.value, source[n - 1]);
  }
  assert.deepEqual(sent, [undefined, ...[2, 3, 4, 5, 6, 7].map(reference)]);
});

test("a failed recent catalogue does not hide or defer a valid exact read, including a historical frame", async () => {
  const recent = deferred<unknown>();
  const calls: (PreviewFrameReference | undefined)[] = [];
  const historical = frame(20);
  const reads = new AttemptFrameReads(scope, async (ref) => {
    calls.push(ref);
    return ref ? [historical] : recent.promise;
  });
  const loading = reads.readRecent(0);
  await reads.readExact(0, reference(20));
  assert.deepEqual(calls, [undefined, reference(20)]);
  assert.equal(reads.getSnapshot().recent?.phase, "reading");
  const exact = reads.getSnapshot().exact;
  assert(exact?.phase === "ready");
  assert.deepEqual(exact.value, historical);
  recent.reject(new Error("RECENT_ARCHIVE_MISSING"));
  await loading;
  assert.equal(reads.getSnapshot().exact, exact);
  assert.deepEqual(reads.getSnapshot().recent, {
    key: "0",
    phase: "error",
    message: "Error: RECENT_ARCHIVE_MISSING",
  });
});

test("an exact refusal never serves a same-ID image from recent metadata", async () => {
  const reads = new AttemptFrameReads(scope, async (ref) => {
    if (ref?.frameId === "frame-2") return [];
    if (ref) throw Error("EXACT_UNAVAILABLE");
    return [frame(1), frame(2)];
  });
  await reads.readRecent(0);
  await reads.readExact(0, reference(1));
  assert.equal(reads.getSnapshot().exact?.phase, "error");
  assert.match(JSON.stringify(reads.getSnapshot().exact), /EXACT_UNAVAILABLE/);
  await reads.readExact(0, reference(2));
  assert.equal(reads.getSnapshot().exact?.phase, "error");
  assert.match(
    JSON.stringify(reads.getSnapshot().exact),
    /PREVIEW_FEEDBACK_REFERENCE_MISMATCH/,
  );
  assert.equal(
    JSON.stringify(reads.getSnapshot()).includes("data:image"),
    false,
  );
});

test("late exact results cannot replace the active frame or revive a cleared selection", async () => {
  const slow = deferred<unknown>();
  const other = deferred<unknown>();
  const reads = new AttemptFrameReads(scope, async (ref) => {
    if (ref?.frameId === "frame-1") return slow.promise;
    if (ref?.frameId === "frame-3") return other.promise;
    return [frame(2)];
  });
  const old = reads.readExact(0, reference(1));
  assert.equal(reads.getSnapshot().exact?.phase, "reading");
  await reads.readExact(0, reference(2));
  const current = reads.getSnapshot().exact;
  assert(current?.phase === "ready");
  assert.equal(current.value.id, "frame-2");
  slow.resolve([frame(1)]);
  await old;
  assert.equal(reads.getSnapshot().exact, current);
  const inFlight = reads.readExact(0, reference(3));
  await reads.readExact(0);
  other.resolve([frame(3)]);
  await inFlight;
  assert.equal(reads.getSnapshot().exact, undefined);
});

test("ordered project/attempt transitions and explicit refresh invalidate both old read epochs", async () => {
  const older = deferred<unknown>();
  const oldRecent = deferred<unknown>();
  let listCalls = 0;
  let exactCalls = 0;
  const newer = frame(1);
  newer.frame.revision = 2;
  const reads = new AttemptFrameReads(scope, async (ref) => {
    if (!ref) return ++listCalls === 1 ? oldRecent.promise : [newer];
    return ++exactCalls === 1 ? older.promise : [newer];
  });
  const pendingRecent = reads.readRecent(0);
  const pendingExact = reads.readExact(0, reference(1));
  reads.cancelRecent();
  reads.cancelExact();
  await Promise.all([reads.readRecent(1), reads.readExact(1, reference(1))]);
  const refreshed = reads.getSnapshot();
  assert(
    refreshed.exact?.phase === "ready" &&
      refreshed.exact.value.frame.revision === 2,
  );
  const switched = new AttemptFrameReads(
    { ...scope, projectId: "q", attemptId: "new" },
    async () => [frame(1)],
  );
  await switched.readExact(0, reference(1));
  assert.match(
    JSON.stringify(switched.getSnapshot()),
    /PREVIEW_FEEDBACK_ATTEMPT_MISMATCH/,
  );
  older.resolve([frame(1)]);
  oldRecent.resolve([frame(1)]);
  await Promise.all([pendingRecent, pendingExact]);
  assert.equal(reads.getSnapshot(), refreshed);
});
