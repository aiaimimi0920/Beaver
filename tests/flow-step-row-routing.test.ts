import assert from "node:assert/strict";
import test from "node:test";
import { defaultStep } from "../src/ui/validation/flow";
import {
  editFlowStepRows,
  flowStepRowIndex,
  initialFlowStepRowIds,
} from "../src/ui/validation/flow-step-rows";

test("stable UI row handles resolve the correct step even after reordering duplicates", () => {
  const first = defaultStep("waitFor", "duplicate");
  const second = defaultStep("capture", "duplicate");
  const steps = [first, second, defaultStep("wait", "background")];
  const ids = initialFlowStepRowIds(steps);
  const moved = editFlowStepRows(steps, ids, { kind: "moveUp", index: 1 });
  assert.ok(moved);
  assert.equal(flowStepRowIndex(moved.steps, moved.rows, ids.ids[0]!), 1);
  assert.equal(flowStepRowIndex(moved.steps, moved.rows, ids.ids[1]!), 0);
  assert.equal(moved.steps[1], first);
  assert.equal(moved.steps[0], second);
});

test("an obsolete row handle is never applied to the new row at its former index", () => {
  const steps = [defaultStep("waitFor"), defaultStep("capture")];
  const ids = initialFlowStepRowIds(steps);
  const removed = editFlowStepRows(steps, ids, { kind: "remove", index: 0 });
  assert.ok(removed);
  const appended = editFlowStepRows(removed.steps, removed.rows, {
    kind: "append",
    step: defaultStep("action"),
  });
  assert.ok(appended);
  assert.equal(
    flowStepRowIndex(appended.steps, appended.rows, ids.ids[0]!),
    -1,
  );
  assert.equal(flowStepRowIndex(appended.steps, appended.rows, ids.ids[1]!), 0);
  assert.equal(flowStepRowIndex([], appended.rows, ids.ids[1]!), -1);
});
