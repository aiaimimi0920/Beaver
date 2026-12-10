import assert from "node:assert/strict";
import test from "node:test";
import {
  applyBoardPositions,
  captureBoardPositions,
  restoreBoardFocus,
  TaskBoardBrowse,
} from "../src/ui/task-board-browse";

test("session navigation preserves only its own browse context and consumes explicit return once", () => {
  const source = new TaskBoardBrowse();
  const other = new TaskBoardBrowse();
  source.filters = { query: "城门", direction: "visual" };
  source.offsets = { review: 120 };
  assert.equal(source.takeReturnFocus(), undefined);
  source.opened("exact-task");
  assert.equal(source.takeReturnFocus(), undefined, "opening is not return");
  source.returned();
  assert.equal(other.takeReturnFocus(), undefined);
  assert.equal(source.takeReturnFocus(), "exact-task");
  assert.equal(source.takeReturnFocus(), undefined);
  source.returned();
  assert.equal(
    source.takeReturnFocus(),
    undefined,
    "direct route has no origin",
  );
  assert.deepEqual(other.filters, { query: "", direction: "all" });
  assert.deepEqual(other.offsets, {});
  source.reset();
  assert.deepEqual(source.filters, other.filters);
  assert.deepEqual(source.offsets, other.offsets);
});

function boardFixture() {
  const focused: string[] = [];
  const review = {
    scrollTop: 55,
    getBoundingClientRect: () => ({ top: 10, bottom: 100 }),
  };
  const queued = { scrollTop: 250 };
  const tasks = [
    {
      dataset: { boardTask: "similarly named card" },
      focus: () => focused.push("unexpected card"),
    },
    {
      dataset: { boardTask: "matching id" },
      parentElement: review,
      getBoundingClientRect: () => ({ top: 130, bottom: 150 }),
      focus: ({ preventScroll }: FocusOptions) =>
        focused.push(preventScroll ? "exact" : "scrolled active viewport"),
    },
  ];
  const board = {
    querySelector: (lookup: string) =>
      lookup.includes("review")
        ? review
        : lookup.includes("queued")
          ? queued
          : lookup.includes("input")
            ? { focus: () => focused.push("search") }
            : null,
    querySelectorAll: () => tasks,
  } as unknown as HTMLElement;
  return { board, review, queued, focused };
}

test("return uses exact id and only reveals its own offscreen lane", () => {
  const { board, review, queued, focused } = boardFixture();
  const browse = new TaskBoardBrowse();
  captureBoardPositions(board, browse);
  assert.deepEqual(browse.offsets, { queued: 250, review: 55 });
  review.scrollTop = queued.scrollTop = 0;
  applyBoardPositions(board, browse);
  assert.equal(review.scrollTop, 55);
  assert.equal(queued.scrollTop, 250);
  restoreBoardFocus(board, browse);
  assert.deepEqual(focused, []);
  browse.opened("matching id");
  browse.returned();
  restoreBoardFocus(board, browse);
  assert.equal(review.scrollTop, 105);
  assert.equal(queued.scrollTop, 250);
  assert.deepEqual(focused, ["exact"]);
  restoreBoardFocus(board, browse);
  assert.deepEqual(focused, ["exact"]);
});

test("filtered or removed exact task falls back only to the search field", () => {
  const { board, review, queued, focused } = boardFixture();
  const browse = new TaskBoardBrowse();
  browse.opened("absent id");
  browse.returned();
  restoreBoardFocus(board, browse);
  assert.equal(review.scrollTop, 55);
  assert.equal(queued.scrollTop, 250);
  assert.deepEqual(focused, ["search"]);
});
