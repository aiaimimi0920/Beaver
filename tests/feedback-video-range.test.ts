import assert from "node:assert/strict";
import test from "node:test";
import { parseFeedbackVideoRange } from "../src/ui/validation/feedback-video-range";

test("valid evidence bounds retain actual zero, exact fractional values and equal endpoints", () => {
  assert.deepEqual(
    parseFeedbackVideoRange(["0", "0"], { start: 0, end: 2.5 }),
    [0, 0],
  );
  const bounds = { start: 4.25, end: 10.75 };
  assert.deepEqual(
    parseFeedbackVideoRange(["7.125", "7.125"], bounds),
    [7.125, 7.125],
  );
  assert.deepEqual(
    parseFeedbackVideoRange(["4.25", "10.750"], bounds),
    [4.25, 10.75],
  );
  assert.deepEqual(parseFeedbackVideoRange(["5.00", "6e0"], bounds), [5, 6]);
});

test("blank, invalid, reversed and out-of-bounds edits do not become an attachment", () => {
  const bounds = { start: 4.25, end: 10.75 };
  const invalid: [string, string][] = [
    ["", "8.5"],
    ["4.25", " "],
    ["0", "8.5"],
    ["7.125", "6.1"],
    ["4.25", "10.751"],
    ["NaN", "8.5"],
    ["4.25", "Infinity"],
    ["4.25", "1e400"],
    ["0x5", "8.5"],
  ];
  for (const raw of invalid)
    assert.equal(parseFeedbackVideoRange(raw, bounds), null);
  assert.equal(
    parseFeedbackVideoRange(["0", "0"], { start: Number.NaN, end: 1 }),
    null,
  );
});
