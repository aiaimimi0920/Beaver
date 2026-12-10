import assert from "node:assert/strict";
import test from "node:test";
import { evidenceRegion } from "../src/ui/validation/EvidenceViewer";

test("an evidence rectangle keeps normal and reversed normalized coordinates", () => {
  const first = { x: 0.25, y: 0.25 };
  const end = { x: 0.75, y: 0.5 };
  assert.deepEqual(evidenceRegion(first, end), [0.25, 0.25, 0.5, 0.25]);
  assert.deepEqual(evidenceRegion(end, first), [0.25, 0.25, 0.5, 0.25]);
});

test("a captured pointer release may extend outside the current image, but the region is clipped", () => {
  assert.deepEqual(
    evidenceRegion({ x: 0.25, y: 0.5 }, { x: 2, y: -1 }),
    [0.25, 0, 0.75, 0.5],
  );
  assert.equal(
    evidenceRegion({ x: -0.25, y: 0.5 }, { x: 0.5, y: 0.5 }),
    undefined,
    "a drag must start inside the decoded image",
  );
});

test("a region must exceed the existing minimum on both axes and use finite coordinates", () => {
  const zero = { x: 0, y: 0 };
  assert.equal(evidenceRegion(zero, { x: 0.005, y: 0.5 }), undefined);
  assert.equal(evidenceRegion(zero, { x: 0.5, y: 0.005 }), undefined);
  assert.deepEqual(
    evidenceRegion(zero, { x: 0.006, y: 0.5 }),
    [0, 0, 0.006, 0.5],
  );
  assert.equal(evidenceRegion(zero, { x: Infinity, y: 0.5 }), undefined);
  assert.equal(evidenceRegion({ x: NaN, y: 0 }, { x: 0.5, y: 0.5 }), undefined);
});
