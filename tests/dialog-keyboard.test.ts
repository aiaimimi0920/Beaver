import assert from "node:assert/strict";
import test from "node:test";
import { shouldDismissDialog } from "../src/ui/dialog-keyboard";

const escape = {
  key: "Escape",
  keyCode: 27,
  isComposing: false,
  defaultPrevented: false,
};

test("ordinary Escape dismisses a dialog without taking over other shortcuts", () => {
  assert.equal(shouldDismissDialog(escape), true);
  assert.equal(
    shouldDismissDialog({ ...escape, key: "Tab", keyCode: 9 }),
    false,
  );
  assert.equal(
    shouldDismissDialog({ ...escape, key: "Enter", keyCode: 13 }),
    false,
  );
});

test("an Escape used by an input method or handled by a child leaves the dialog alone", () => {
  assert.equal(shouldDismissDialog({ ...escape, isComposing: true }), false);
  assert.equal(shouldDismissDialog({ ...escape, keyCode: 229 }), false);
  assert.equal(
    shouldDismissDialog({ ...escape, defaultPrevented: true }),
    false,
  );
  assert.equal(shouldDismissDialog(escape), true);
});
