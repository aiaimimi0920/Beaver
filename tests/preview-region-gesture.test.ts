import assert from "node:assert/strict";
import test from "node:test";
import type { ImageRegion } from "../src/shared/object-rework-image";
import {
  imagePointer,
  paintDraftRegion,
  PreviewRegionGesture,
} from "../src/ui/object-preview/preview-region-gesture";

const frame = "scope:frame-one";
const nextFrame = "scope:frame-two";
const from = { x: 0.75, y: 0.75 };
const to = { x: 0.25, y: 0.125 };
const bounds = { left: 12, top: 20, width: 48, height: 64 };

function fixture() {
  const frames: { work: () => void; cancelled: boolean }[] = [];
  const rendered: (ImageRegion | null)[] = [];
  let released = 0;
  const gesture = new PreviewRegionGesture(
    (r) => rendered.push(r),
    (work) => {
      const tick = { work, cancelled: false };
      frames.push(tick);
      return () => (tick.cancelled = true);
    },
  );
  return {
    gesture,
    frames,
    rendered,
    begin: (pointMode = false, pointer = 1, scope = frame) =>
      gesture.begin(pointer, scope, from, pointMode, () => released++),
    released: () => released,
  };
}

test("box paints only the latest move each frame and commits the exact shown rectangle", () => {
  const f = fixture();
  f.begin();
  let readBounds = 0;
  for (let i = 0; i < 15; i++)
    f.gesture.move(1, frame, () => {
      readBounds++;
      return to;
    });
  assert.equal(f.frames.length, 1);
  assert.equal(readBounds, 0);
  assert.deepEqual(f.rendered, []);
  f.frames[0]!.work();
  assert.equal(readBounds, 1);
  assert.deepEqual(f.rendered, [
    { x: 0.25, y: 0.125, width: 0.5, height: 0.625, prompt: "" },
  ]);
  assert.deepEqual(f.gesture.finish(1, frame, to)?.region, f.rendered[0]);
  assert.equal(f.released(), 1);
  assert.equal(f.rendered.at(-1), null);
});

test("hover and secondary pointers never sample layout or claim the gesture", () => {
  const f = fixture();
  f.gesture.move(1, frame, () => assert.fail("idle move sampled layout"));
  f.begin();
  assert.equal(f.begin(false, 2), false);
  f.gesture.move(2, frame, () => assert.fail("foreign move sampled layout"));
  assert.equal(f.gesture.finish(2, frame, to), null);
  assert.equal(f.gesture.cancel(2, frame), false);
  assert.equal(f.frames.length, 0);
  assert.equal(f.gesture.finish(1, frame, to)?.from, from);
});

test("escape, capture loss and scope cleanup leave no commit or late paint", () => {
  const f = fixture();
  f.begin();
  f.gesture.move(1, frame, () => to);
  assert.equal(f.gesture.cancel(), true);
  assert.equal(f.gesture.cancel(), false);
  assert.equal(f.frames[0]?.cancelled, true);
  assert.equal(f.released(), 1);
  assert.equal(f.gesture.finish(1, frame, to), null);
  assert.equal(f.begin(false, 1, nextFrame), true);
  f.gesture.move(1, nextFrame, () => ({ x: 1, y: 1 }));
  f.frames[0]!.work(); // Old callback racing cancellation.
  assert.deepEqual(f.rendered, [null]);
  assert.equal(f.gesture.finish(1, frame, to), null);
  assert.equal(f.gesture.cancel(1, frame), false);
  f.frames[1]!.work();
  assert.deepEqual(f.rendered.at(-1), {
    x: 0.75,
    y: 0.75,
    width: 0.25,
    height: 0.25,
    prompt: "",
  });
  assert.equal(f.gesture.cancel(1, nextFrame), true);
  assert.equal(f.released(), 2);
});

test("point mode does not draw a box or replace the established click coordinates", () => {
  const f = fixture();
  f.begin(true);
  f.gesture.move(1, frame, () => assert.fail("point move sampled layout"));
  assert.equal(f.frames.length, 0);
  assert.deepEqual(f.gesture.finish(1, frame, from), {
    from,
    to: from,
    pointMode: true,
    region: null,
  });
});

test("reverse and bounded geometry share the existing image normalization", () => {
  const f = fixture();
  f.begin();
  const outside = imagePointer(bounds, 84, 0)!;
  f.gesture.move(1, frame, () => outside);
  f.frames[0]!.work();
  assert.deepEqual(f.rendered.at(-1), {
    x: 0.75,
    y: 0,
    width: 0.25,
    height: 0.75,
    prompt: "",
  });
  assert.deepEqual(f.gesture.finish(1, frame, outside)?.region, f.rendered[0]);
  assert.equal(imagePointer({ ...bounds, width: 0 }, 44, 44), null);
});

test("a zero-area drag or vanished surface submits no rectangle", () => {
  const f = fixture();
  f.begin();
  assert.equal(f.gesture.finish(1, frame, from)?.region, null);
  f.begin();
  assert.equal(f.gesture.finish(1, frame, null), null);
  assert.equal(f.released(), 2);
});

test("the temporary PNG outline uses the committed coordinate space but stays hidden after cancellation", () => {
  const attrs = new Map<string, string>([["visibility", "hidden"]]);
  const element = {
    setAttribute: (name: string, value: string) => attrs.set(name, value),
  } as unknown as SVGRectElement;
  const queue: (() => void)[] = [];
  const gesture = new PreviewRegionGesture(
    (region) => paintDraftRegion(element, region),
    (paint) => {
      queue.push(paint);
      return () => {};
    },
  );
  const pngScope = "review:png-sha-A";
  assert(gesture.begin(1, pngScope, from, false, () => {}));
  gesture.move(1, pngScope, () => to);
  queue.shift()!();
  assert.deepEqual(
    new Map(attrs),
    new Map([
      ["visibility", "visible"],
      ["x", "250"],
      ["y", "125"],
      ["width", "500"],
      ["height", "625"],
    ]),
  );
  gesture.move(1, pngScope, () => ({ x: 0, y: 0 }));
  assert(gesture.cancel());
  queue.shift()!(); // A stale paint after Escape or a different image SHA.
  assert.equal(attrs.get("visibility"), "hidden");
  assert.equal(gesture.finish(1, pngScope, to), null);
});
