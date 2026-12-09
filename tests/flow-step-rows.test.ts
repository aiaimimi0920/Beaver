import assert from "node:assert/strict";
import test from "node:test";
import { defaultStep } from "../src/ui/validation/flow";
import {
  editFlowStepRows,
  initialFlowStepRowIds,
} from "../src/ui/validation/flow-step-rows";

test("moving duplicate editable identifiers carries each original row identity and step payload", () => {
  const first = defaultStep("waitFor", "duplicate");
  const second = defaultStep("capture", "duplicate");
  const later = defaultStep("wait", "other");
  const steps = [first, second, later];
  const ids = initialFlowStepRowIds(steps);
  const next = editFlowStepRows(steps, ids, { kind: "moveUp", index: 1 });
  assert.ok(next);
  assert.deepEqual(next.rows.ids, [1, 0, 2]);
  assert.deepEqual(next.steps, [second, first, later]);
  assert.equal(next.steps[1], first);
  assert.deepEqual(ids.ids, [0, 1, 2]);
  assert.doesNotMatch(JSON.stringify(next.steps), /nextId|rowId/);
});

test("removing an adjacent row and appending another never reuses or shifts a surviving row identity", () => {
  const steps = [
    defaultStep("wait"),
    defaultStep("waitFor"),
    defaultStep("capture"),
  ];
  const ids = initialFlowStepRowIds(steps);
  const removed = editFlowStepRows(steps, ids, { kind: "remove", index: 0 });
  assert.ok(removed);
  assert.deepEqual(removed.rows.ids, [1, 2]);
  const added = editFlowStepRows(removed.steps, removed.rows, {
    kind: "append",
    step: defaultStep("action", steps[1]?.id),
  });
  assert.ok(added);
  assert.deepEqual(added.rows.ids, [1, 2, 3]);
  assert.equal(added.steps[0], steps[1]);
  assert.equal(added.steps[2]?.id, added.steps[0]?.id);
});

test("invalid structural changes cannot misalign row identities and step records", () => {
  const steps = [defaultStep("waitFor")];
  const ids = initialFlowStepRowIds(steps);
  for (const index of [-1, 0, 10])
    assert.equal(
      editFlowStepRows(steps, ids, { kind: "moveUp", index }),
      undefined,
    );
  assert.equal(
    editFlowStepRows(steps, ids, { kind: "remove", index: 10 }),
    undefined,
  );
  assert.equal(
    editFlowStepRows([], ids, { kind: "append", step: steps[0]! }),
    undefined,
  );
});
