import assert from "node:assert/strict";
import test from "node:test";
import {
  frozenImagePreviewStyle,
  frozenPixelInspectionWidth,
} from "../src/ui/FrozenMedia";

test("small frozen artwork has an optional 4× inspection width", () => {
  assert.equal(frozenPixelInspectionWidth(16, 16), 64);
  assert.equal(frozenPixelInspectionWidth(32, 128), 128);
  assert.equal(frozenPixelInspectionWidth(128, 24), 512);
});

test("unavailable dimensions and ordinary artwork keep the original size", () => {
  for (const [width, height] of [
    [0, 16],
    [16, 0],
    [320, 180],
    [32, 129],
    [129, 32],
  ] as const) {
    assert.equal(frozenPixelInspectionWidth(width, height), null);
  }
});

test("pixel inspection does not squeeze its 4× image into the normal fitted bounds", () => {
  const normal = frozenImagePreviewStyle();
  assert.equal(normal.maxWidth, "100%");
  assert.equal(normal.maxHeight, "32rem");
  assert.equal(normal.objectFit, "contain");
  assert.equal(normal.imageRendering, undefined);

  const width = frozenPixelInspectionWidth(101, 19);
  assert.equal(width, 404);
  const enlarged = frozenImagePreviewStyle(width ?? undefined);
  assert.equal(enlarged.width, 404);
  assert.equal(enlarged.maxWidth, "none");
  assert.equal(enlarged.maxHeight, "none");
  assert.equal(enlarged.imageRendering, "pixelated");
});
