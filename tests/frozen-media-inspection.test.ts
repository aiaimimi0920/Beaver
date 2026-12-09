import assert from "node:assert/strict";
import test from "node:test";
import { frozenPixelInspectionWidth } from "../src/ui/FrozenMedia";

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
