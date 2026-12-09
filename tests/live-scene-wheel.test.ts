import assert from "node:assert/strict";
import test from "node:test";
import { acceptLiveCameraWheel } from "../src/ui/object-preview/LiveScenePreview";
import {
  initialCamera,
  LiveScenePreview,
  type CameraView,
} from "../src/ui/object-preview/live-scene-preview";

type WheelFields = Pick<
  WheelEvent,
  "altKey" | "ctrlKey" | "metaKey" | "shiftKey" | "deltaX" | "deltaY"
>;
function wheel(values: Partial<WheelFields> = {}, cancelable = true) {
  return Object.assign(new Event("wheel", { cancelable }), {
    altKey: false,
    ctrlKey: false,
    metaKey: false,
    shiftKey: false,
    deltaX: 0,
    deltaY: 120,
    ...values,
  });
}

function fixture() {
  type Command = { revision: number; frozen: boolean; camera: CameraView };
  const writes: Command[] = [];
  let finishSave!: () => void;
  const receipt = new Promise<void>((done) => {
    finishSave = done;
  });
  let frame = {
    sessionId: "s",
    sequence: 1,
    revision: 0,
    frozen: false,
    width: 960,
    height: 540,
    sha256: "a".repeat(64),
    dataUrl: "data:image/png;base64,AA==",
    engine: "4",
    camera: {
      transform: Array.from({ length: 4 }, () => [0, 0, 0]),
      projection: Array.from({ length: 4 }, () => [0, 0, 0, 0]),
      near: 0.1,
      far: 100,
      mode: 0,
    },
  };
  const session = new LiveScenePreview(
    "p",
    "r",
    "snapshot",
    async (method, raw) => {
      if (method === "validation.preview.view") {
        const input = raw as Command;
        writes.push(input);
        frame = {
          ...frame,
          revision: input.revision,
          frozen: input.frozen,
          sequence: frame.sequence + 1,
        };
        return {};
      }
      if (method === "validation.preview.capture") return receipt;
      if (method === "validation.preview.close") return { closed: true };
      return {
        projectId: "p",
        runId: "r",
        snapshotId: "snapshot",
        sessionId: "s",
        status: "ready",
        error: null,
        frame,
      };
    },
  );
  return { session, writes, finishSave };
}

test("only accepted live camera revisions consume wheel scroll, including reverse from the limit", async () => {
  const { session, writes } = fixture();
  await session.refresh();
  const forward = wheel({ deltaY: 4200 });
  const start = initialCamera();
  const clamped = acceptLiveCameraWheel(forward, session, start);
  assert.equal(clamped.zoom, 4);
  assert.ok(forward.defaultPrevented);
  assert.equal(writes.length, 1);
  await session.refresh();

  const over = wheel();
  assert.equal(acceptLiveCameraWheel(over, session, clamped), clamped);
  assert.equal(over.defaultPrevented, false);
  assert.equal(session.getSnapshot().revision, 1);
  assert.equal(writes.length, 1);

  const reverse = wheel({ deltaY: -250 });
  const back = acceptLiveCameraWheel(reverse, session, clamped);
  assert.equal(back.zoom, 3.75);
  assert.ok(reverse.defaultPrevented);
  assert.deepEqual(
    writes.map(({ camera }) => camera.zoom),
    [4, 3.75],
  );
  session.close();
});

test("modifiers, horizontal touchpad gestures and non-cancelable events stay with the browser", async () => {
  const { session, writes } = fixture();
  await session.refresh();
  const start = initialCamera();
  for (const event of [
    wheel({ ctrlKey: true }),
    wheel({ metaKey: true }),
    wheel({ shiftKey: true }),
    wheel({ altKey: true }),
    wheel({ deltaY: 12, deltaX: -130 }),
    wheel({ deltaY: 0 }),
    wheel({}, false),
  ]) {
    assert.equal(acceptLiveCameraWheel(event, session, start), start);
    assert.equal(event.defaultPrevented, false);
  }
  const consumed = wheel();
  consumed.preventDefault();
  assert.equal(acceptLiveCameraWheel(consumed, session, start), start);
  assert.equal(writes.length, 0);
  session.close();
});

test("unready, saving and frozen previews leave wheel scroll alone without changing the next live zoom", async () => {
  const { session, writes, finishSave } = fixture();
  const start = initialCamera();
  const fallsThrough = () => {
    const event = wheel();
    assert.equal(acceptLiveCameraWheel(event, session, start), start);
    assert.equal(event.defaultPrevented, false);
  };
  fallsThrough();
  await session.refresh();
  const saving = session.capture();
  fallsThrough();
  assert.equal(writes.length, 0);
  finishSave();
  await saving;

  session.setFrozen(true);
  await session.refresh();
  fallsThrough();
  assert.equal(writes.length, 1);

  session.setFrozen(false);
  await session.refresh();
  const accepted = wheel();
  assert.equal(acceptLiveCameraWheel(accepted, session, start).zoom, 0.12);
  assert.ok(accepted.defaultPrevented);
  assert.deepEqual(
    writes.map(({ revision }) => revision),
    [1, 2, 3],
  );
  session.close();
});
