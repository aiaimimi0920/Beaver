import assert from "node:assert/strict";
import test from "node:test";
import { AnimationClip, Object3D, VectorKeyframeTrack } from "three";
import { ModelPreviewAnimation } from "../src/ui/model-preview-animation";
import { ModelPreviewPaint } from "../src/ui/model-preview-paint";

function clip(name: string, end: number) {
  return new AnimationClip(name, 1, [
    new VectorKeyframeTrack(".position", [0, 1], [0, 0, 0, end, 0, 0]),
  ]);
}
function model() {
  const scene = new Object3D();
  scene.position.set(5, 0, 0);
  return scene;
}
function near(value: number, expected: number) {
  assert(Math.abs(value - expected) < 0.0001, value + " != " + expected);
}

test("play interpolates the selected author's keys without moving the initial pose", () => {
  const scene = model();
  const animation = new ModelPreviewAnimation(scene, [
    clip("Swim", 10),
    clip("Dash", 20),
  ]);
  assert.deepEqual(
    animation.clips.map((item) => item.name),
    ["Swim", "Dash"],
  );
  assert(!animation.frame(0));
  assert.equal(scene.position.x, 5);
  assert(animation.toggle());
  assert(animation.frame(1000));
  near(scene.position.x, 0);
  animation.frame(1080);
  near(scene.position.x, 0.8);

  animation.select(1);
  assert(!animation.frame(1500));
  near(scene.position.x, 5);
  assert(animation.toggle());
  animation.frame(1600);
  animation.frame(1680);
  near(scene.position.x, 1.6);
  animation.close();
  near(scene.position.x, 5);
  assert(!animation.toggle());
  assert(!animation.frame(1700));
});

test("paused and hidden time cannot advance the viewed pose", () => {
  const scene = model();
  const animation = new ModelPreviewAnimation(scene, [clip("Loop", 10)]);
  animation.toggle();
  animation.frame(0);
  animation.frame(100);
  near(scene.position.x, 1);
  assert(!animation.toggle());
  assert(!animation.frame(10_000));
  near(scene.position.x, 1);
  assert(animation.toggle());
  animation.frame(30_000);
  near(scene.position.x, 1);
  animation.frame(30_050);
  near(scene.position.x, 1.5);

  animation.resetClock(); // Existing visibility/context-loss handlers call this.
  animation.frame(70_000);
  near(scene.position.x, 1.5);
  animation.frame(70_040);
  near(scene.position.x, 1.9);
  animation.close();
});

test("only a visible playing preview keeps requesting paints", () => {
  const scene = model();
  const animation = new ModelPreviewAnimation(scene, [clip("Loop", 10)]);
  const callbacks = new Map<number, () => void>();
  let serial = 0;
  let now = 0;
  let visible = true;
  let paints = 0;
  const paint = new ModelPreviewPaint(
    () => visible,
    () => {
      paints++;
      if (animation.frame(now)) paint.request();
    },
    {
      request(work) {
        callbacks.set(++serial, work);
        return serial;
      },
      cancel(frame) {
        callbacks.delete(frame);
      },
    },
  );
  function tick(ms: number) {
    now = ms;
    for (const [frame, callback] of [...callbacks]) {
      callbacks.delete(frame);
      callback();
    }
  }

  paint.request();
  tick(1);
  assert.equal(paints, 1);
  assert.equal(callbacks.size, 0);
  animation.toggle();
  paint.request();
  tick(11);
  assert.equal(callbacks.size, 1);
  visible = false;
  animation.resetClock();
  paint.cancel();
  tick(15_000);
  assert.equal(paints, 2);
  assert.equal(callbacks.size, 0);
  visible = true;
  paint.request();
  tick(15_010);
  near(scene.position.x, 0);
  assert.equal(callbacks.size, 1);
  animation.toggle();
  tick(15_020);
  assert.equal(callbacks.size, 0);
  paint.close();
  animation.close();
  paint.request();
  assert.equal(callbacks.size, 0);
  assert.equal(scene.position.x, 5);
});

test("static and zero-duration assets stay passive", () => {
  const scene = model();
  const animation = new ModelPreviewAnimation(scene, [
    new AnimationClip("Empty", 0, []),
  ]);
  assert.deepEqual(animation.clips, []);
  assert(!animation.toggle());
  assert(!animation.frame(1000));
  assert.equal(scene.position.x, 5);
});
