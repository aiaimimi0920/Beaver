import assert from "node:assert/strict";
import test from "node:test";
import { paginateText } from "../src/shared/pagination";
import { layoutPagedText } from "../src/ui/paged-text-layout";

test("every streamed split, including inside a surrogate pair, matches full pagination", () => {
  for (const text of [
    "",
    "\n\n\n\n",
    "a\rb\r\n\n\t",
    "开头\n\n再换行🙂\u0301\t保持所有符号\n".repeat(4),
    "abcdefghijklmnopq\n\n\n尾部 😀 𠮷\n",
  ]) {
    for (const [columns, rows] of [
      [1, 1],
      [2, 3],
      [7, 2],
      [15, 8],
    ] as const) {
      const full = paginateText(text, columns, rows);
      for (let split = 0; split <= text.length; split++) {
        const earlier = layoutPagedText(text.slice(0, split), columns, rows);
        const merged = layoutPagedText(text, columns, rows, earlier);
        assert.deepEqual(
          merged.pages,
          full,
          `split ${split}, ${columns}×${rows}`,
        );
        assert.equal(merged.pages.join(""), text);
      }
    }
  }
});

test("append preserves previous completed pages, and replacements and resized views reflow", () => {
  const text = "First body\n\n中文🙂 content\n".repeat(30);
  const previous = layoutPagedText(text, 16, 4);
  const original = [...previous.pages];
  const widths = [16, 12, 28];
  assert.equal(layoutPagedText(text, 16, 4, previous), previous);
  const appended = layoutPagedText(text + "\nEmoji续写🙂", 16, 4, previous);
  assert.deepEqual(
    appended.pages.slice(0, original.length - 1),
    original.slice(0, -1),
  );
  assert.deepEqual(
    previous.pages,
    original,
    "retained snapshot must not be mutated",
  );
  for (const input of [
    "",
    text.slice(13),
    text.substring(0, 40),
    "new\n" + text,
  ]) {
    for (const width of widths) {
      assert.deepEqual(
        layoutPagedText(input, width, 4, previous).pages,
        paginateText(input, width, 4),
      );
    }
  }
  assert.deepEqual(
    layoutPagedText(text, 16, 8, previous).pages,
    paginateText(text, 16, 8),
  );
});

test("unresolved CSS metrics can keep a snapshot without initiating another render", () => {
  const previous = layoutPagedText("a🙂b", Number.NaN, Number.NaN);
  assert.equal(
    layoutPagedText("a🙂b", Number.NaN, Number.NaN, previous),
    previous,
  );
});
