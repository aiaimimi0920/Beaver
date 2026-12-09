import assert from "node:assert/strict";
import test from "node:test";
import type { AssetAnnotation, Point } from "../src/shared/asset-task";
import { shouldCommitReferenceAnnotation } from "../src/ui/asset-task/reference-annotation-gesture";

const from: Point = [0.2, 0.4];
const commit = (kind: AssetAnnotation["kind"], to: Point) =>
  shouldCommitReferenceAnnotation({ kind, points: [from, to] }, 640, 360);

test("click-only box and arrow do not become frozen marks, but a brush dab does", () => {
  assert.equal(commit("box", from), false);
  assert.equal(commit("arrow", from), false);
  assert.equal(commit("brush", from), true);
});

test("fractional movement confined to one rendered source pixel is still degenerate", () => {
  const to: Point = [0.2001, 0.4001];
  assert.equal(commit("box", to), false);
  assert.equal(commit("arrow", to), false);
});

test("axis-aligned lines are arrows, not collapsed boxes", () => {
  for (const to of [
    [0.8, 0.4],
    [0.2, 0.2],
  ] satisfies Point[]) {
    assert.equal(commit("box", to), false);
    assert.equal(commit("arrow", to), true);
  }
});

test("one drawn source pixel can form a box or a fine arrow in either direction", () => {
  const diagonal: Point = [0.201, 0.402];
  const horizontal: Point = [0.201, 0.4];
  assert.equal(commit("box", diagonal), true);
  assert.equal(commit("arrow", horizontal), true);
  assert.equal(
    shouldCommitReferenceAnnotation(
      { kind: "box", points: [diagonal, from] },
      640,
      360,
    ),
    true,
  );
});

test("source dimensions, not pointer/CSS distance, determine endpoint pixels", () => {
  const mark: AssetAnnotation = {
    kind: "box",
    points: [from, [0.2005, 0.401]],
  };
  assert.equal(shouldCommitReferenceAnnotation(mark, 640, 360), false);
  assert.equal(shouldCommitReferenceAnnotation(mark, 1280, 960), true);
  assert.equal(shouldCommitReferenceAnnotation(mark, 1, 960), false);
});

test("incomplete gesture cannot create frozen evidence", () => {
  assert.equal(
    shouldCommitReferenceAnnotation(
      { kind: "brush", points: [from] },
      640,
      360,
    ),
    false,
  );
});
