import assert from "node:assert/strict";
import test from "node:test";
import {
  ModelPreviewPaint,
  modelPreviewPixelRatio,
  modelPreviewViewport,
} from "../src/ui/model-preview-paint";

function frames() {
  let serial = 0;
  const queued = new Map<number, () => void>();
  return {
    queued,
    request(callback: () => void) {
      queued.set(++serial, callback);
      return serial;
    },
    cancel(frame: number) {
      queued.delete(frame);
    },
    tick() {
      for (const [frame, paint] of [...queued]) {
        queued.delete(frame);
        paint();
      }
    },
  };
}

test("load, layout and controls invalidations queue one paint and then go idle", () => {
  let paints = 0;
  const clock = frames();
  const model = new ModelPreviewPaint(
    () => true,
    () => paints++,
    clock,
  );
  for (let change = 0; change < 10; change++) model.request();
  assert.equal(clock.queued.size, 1);
  clock.tick();
  for (let idle = 0; idle < 50; idle++) clock.tick();
  assert.equal(clock.queued.size, 0);
  assert.equal(paints, 1);
  model.request();
  clock.tick();
  assert.equal(paints, 2);
});

test("a change during damping paint schedules each successor until motion stops", () => {
  let paints = 0;
  const clock = frames();
  const model = new ModelPreviewPaint(
    () => true,
    () => {
      if (++paints < 7) model.request();
    },
    clock,
  );
  model.request();
  for (let step = 1; step <= 7; step++) {
    assert.equal(clock.queued.size, 1);
    clock.tick();
    assert.equal(paints, step);
  }
  assert.equal(clock.queued.size, 0);
});

test("hidden/outdated frames don't paint and visible invalidation can recover", () => {
  let visible = true;
  let paints = 0;
  const clock = frames();
  const model = new ModelPreviewPaint(
    () => visible,
    () => paints++,
    clock,
  );
  model.request();
  const canceledCallback = [...clock.queued.values()][0]!;
  visible = false;
  model.cancel();
  model.request();
  assert.equal(clock.queued.size, 0);
  assert.equal(paints, 0);
  visible = true;
  model.request();
  canceledCallback();
  assert.equal(clock.queued.size, 1);
  assert.equal(paints, 0);
  clock.tick();
  assert.equal(paints, 1);

  model.request();
  visible = false; // A CSS hide can precede its resize notification.
  clock.tick();
  assert.equal(paints, 1);
  assert.equal(clock.queued.size, 0);
});

test("disposing a replaced preview prevents queued or late asset work", () => {
  let paints = 0;
  const clock = frames();
  const model = new ModelPreviewPaint(
    () => true,
    () => paints++,
    clock,
  );
  model.request();
  const lateCallback = [...clock.queued.values()][0]!;
  model.close();
  lateCallback();
  model.request();
  assert.equal(paints, 0);
  assert.equal(clock.queued.size, 0);
});

test("a collapsed host can't replace the viewport; fit, fixed mode and DPR stay independent", () => {
  assert.equal(modelPreviewViewport(0, 0, true), null);
  assert.equal(modelPreviewViewport(119, 0, false), null);
  assert.deepEqual(modelPreviewViewport(500, 300, true), {
    width: 500,
    height: 300,
  });
  assert.deepEqual(modelPreviewViewport(500, 300, false), {
    width: 500,
    height: 360,
  });
  assert.equal(modelPreviewPixelRatio(1.5), 1.5);
  assert.equal(modelPreviewPixelRatio(3), 2);
});
