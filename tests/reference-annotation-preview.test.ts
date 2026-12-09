import assert from "node:assert/strict";
import test from "node:test";
import type { AssetAnnotation } from "../src/shared/asset-task";
import { ReferenceAnnotationPreview } from "../src/ui/asset-task/reference-annotation-preview";

type Sample = { x: number; y: number };

function attributes() {
  const properties = new Map<string, string>();
  return {
    getAttribute: (key: string) => properties.get(key) ?? null,
    setAttribute: (key: string, value: string) => properties.set(key, value),
    removeAttribute: (key: string) => properties.delete(key),
  };
}

function fixture() {
  const points: Sample[] = [];
  const scheduled: { run: () => void; cancelled: boolean }[] = [];
  let writes = 0;
  const line = {
    ...attributes(),
    points: {
      clear: () => {
        points.length = 0;
      },
      appendItem: (point: Sample) => {
        writes++;
        points.push(point);
      },
    },
  };
  line.setAttribute("data-arrow-marker", "url(#arrow)");
  const box = attributes();
  const layer = {
    ...attributes(),
    ownerSVGElement: { createSVGPoint: (): Sample => ({ x: 0, y: 0 }) },
    querySelector: (selector: string) =>
      selector === "[data-draft-box]" ? box : line,
  };
  const renderer = new ReferenceAnnotationPreview(
    () => layer as unknown as SVGGElement,
    (run) => {
      const job = { run, cancelled: false };
      scheduled.push(job);
      return () => {
        job.cancelled = true;
      };
    },
  );
  return {
    renderer,
    scheduled,
    points,
    layer,
    box,
    line,
    writes: () => writes,
  };
}

test("coalesces paints while adding each accepted brush sample to SVG once", () => {
  const { renderer, scheduled, points, writes } = fixture();
  const mark: AssetAnnotation = {
    kind: "brush",
    points: [
      [0.25, 0.25],
      [0.25, 0.25],
    ],
  };
  renderer.draw(mark, 640, 360);
  mark.points.push([0.5, 0.5], [0.75, 0.75]);
  renderer.draw(mark, 640, 360);
  assert.equal(scheduled.length, 1);
  assert.deepEqual(points, []);
  scheduled[0]!.run();
  assert.deepEqual(points, [
    { x: 160, y: 90 },
    { x: 160, y: 90 },
    { x: 320, y: 180 },
    { x: 480, y: 270 },
  ]);
  mark.points.push([1, 1]);
  renderer.draw(mark, 640, 360);
  scheduled[1]!.run();
  assert.deepEqual(points.at(-1), { x: 640, y: 360 });
  assert.equal(writes(), 5);
  assert.equal(scheduled.length, 2);
});

test("cancelled paints cannot revive a hidden stroke; another shape has independent geometry", () => {
  const { renderer, scheduled, points, layer, box, line } = fixture();
  const brush: AssetAnnotation = {
    kind: "brush",
    points: [
      [0.25, 0.25],
      [0.5, 0.5],
    ],
  };
  renderer.draw(brush, 640, 360);
  renderer.clear();
  assert.equal(scheduled[0]!.cancelled, true);
  const arrow: AssetAnnotation = {
    kind: "arrow",
    points: [
      [0.25, 0.5],
      [0.75, 0.5],
    ],
  };
  renderer.draw(arrow, 640, 360);
  scheduled[0]!.run();
  assert.deepEqual(points, []);
  scheduled[1]!.run();
  assert.deepEqual(points, [
    { x: 160, y: 180 },
    { x: 480, y: 180 },
  ]);
  assert.equal(line.getAttribute("marker-end"), "url(#arrow)");
  renderer.clear();
  assert.equal(layer.getAttribute("visibility"), "hidden");
  assert.deepEqual(points, []);
  const rect: AssetAnnotation = {
    kind: "box",
    points: [
      [0.75, 0.5],
      [0.25, 0.25],
    ],
  };
  renderer.draw(rect, 640, 360);
  scheduled[2]!.run();
  assert.equal(box.getAttribute("x"), "160");
  assert.equal(box.getAttribute("y"), "90");
  assert.equal(box.getAttribute("width"), "320");
  assert.equal(box.getAttribute("height"), "90");
  assert.equal(line.getAttribute("display"), "none");
});
