import assert from "node:assert/strict";
import test from "node:test";
import {
  blankRequiredFlowLineDraft,
  displayedFlowLineDraft,
  flowLineDraft,
} from "../src/ui/validation/FlowLineListField";

test("multiline draft retains typed blanks and exact rows without changing wire semantics", () => {
  const raw = "\nsaves/开场.tres\n\nsaves/ My Game.tres\nsaves/开场.tres\n";
  const draft = flowLineDraft(raw);
  assert.equal(draft.text, raw);
  assert.deepEqual(draft.items, [
    "saves/开场.tres",
    "saves/ My Game.tres",
    "saves/开场.tres",
  ]);
  assert.deepEqual(flowLineDraft("a\n  \nb").items, ["a", "  ", "b"]);
});

test("copied equivalent lists keep local format; any authoritative change discards it", () => {
  const edit = flowLineDraft("ui_left\n\nui_right\n");
  assert.equal(displayedFlowLineDraft(edit, [...edit.items]), edit);
  assert.equal(displayedFlowLineDraft(edit, ["ui_right", "ui_left"]), null);
  assert.equal(displayedFlowLineDraft(edit, ["ui_left"]), null);
  assert.equal(displayedFlowLineDraft(edit, ["ui_left\nui_right"]), null);
  assert.equal(displayedFlowLineDraft(null, edit.items), null);
});

test("blank separators alone cannot satisfy a required line list", () => {
  const blank = flowLineDraft("\n\n");
  assert.deepEqual(blank.items, []);
  assert.equal(blankRequiredFlowLineDraft(true, blank.text, blank.items), true);
  assert.equal(
    blankRequiredFlowLineDraft(false, blank.text, blank.items),
    false,
  );
  // Use native required validation when the actual textarea is empty.
  assert.equal(blankRequiredFlowLineDraft(true, "", []), false);
  const withValue = flowLineDraft("\nui_left\n\n");
  assert.equal(
    blankRequiredFlowLineDraft(true, withValue.text, withValue.items),
    false,
  );
});
