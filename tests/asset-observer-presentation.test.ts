import assert from "node:assert/strict";
import test from "node:test";
import type { AssetFrame, ObserverStatus } from "../src/shared/asset-task";
import {
  disconnectedObserverStatus,
  presentObserverStatus,
} from "../src/ui/asset-task/observer-presentation";
import { defaultView } from "../src/ui/asset-task/preview-controls";

const frame: AssetFrame = {
  id: "frame-1",
  sessionId: "session-a",
  generation: "generation-a",
  sceneRevision: 2,
  viewRevision: 3,
  width: 8,
  height: 6,
  capturedAt: 100,
  viewMatrix: Array(16).fill(1),
  projectionMatrix: Array(16).fill(1),
};
const sample: ObserverStatus = {
  connected: true,
  taskId: "task-a",
  projectId: "project-a",
  sessionId: frame.sessionId,
  generation: frame.generation,
  frame,
  view: defaultView,
  busy: null,
  error: null,
  mainThreadAt: 100,
};

test("heartbeat, camera acknowledgement and undecoded frame metadata alone do not publish a new render snapshot", () => {
  const first = presentObserverStatus(null, sample);
  for (const status of [
    { ...sample, mainThreadAt: 250 },
    { ...sample, viewRevision: 9, view: { ...defaultView, seq: 9 } },
    { ...sample, sceneRevision: 7, frame: { ...frame, id: "not-loaded-yet" } },
    { ...sample, error: undefined, busy: undefined },
  ])
    assert.equal(presentObserverStatus(first, status), first);
});

test("camera and frame presentation still observes task scope, connection, session and generation changes", () => {
  const first = presentObserverStatus(null, sample);
  for (const status of [
    { ...sample, connected: false },
    { ...sample, projectId: "project-b" },
    { ...sample, taskId: "task-b" },
    { ...sample, sessionId: "session-b" },
    { ...sample, generation: "generation-b" },
  ])
    assert.notEqual(presentObserverStatus(first, status), first);
  const afterFailure = disconnectedObserverStatus(first);
  assert.equal(afterFailure?.connected, false);
  assert.equal(afterFailure?.sessionId, first.sessionId);
  assert.equal(disconnectedObserverStatus(afterFailure), afterFailure);
  assert.equal(disconnectedObserverStatus(null), null);
  assert.notEqual(presentObserverStatus(afterFailure, sample), afterFailure);
});

test("busy kind and visible failure/recovery update state without duplicating an unchanged busy notice", () => {
  const first = presentObserverStatus(null, sample);
  const rendering = { operation: "synthetic rendering", startedAt: 200 };
  const busy = presentObserverStatus(first, { ...sample, busy: rendering });
  assert.equal(busy.busyOperation, rendering.operation);
  assert.equal(
    presentObserverStatus(busy, {
      ...sample,
      busy: { ...rendering, startedAt: 299 },
    }),
    busy,
  );
  const failed = presentObserverStatus(busy, {
    ...sample,
    busy: rendering,
    error: "synthetic host error",
  });
  assert.equal(failed.error, "synthetic host error");
  const recovered = presentObserverStatus(failed, sample);
  assert.equal(recovered.error, undefined);
  assert.equal(recovered.busyOperation, undefined);
  assert.equal(recovered.connected, true);
});
