import assert from "node:assert/strict";
import test from "node:test";
import type { Flow } from "../src/ui/validation/flow";
import {
  canRerunValidationHistory,
  validationWorkbenchRunAction,
  validationWorkbenchTarget,
} from "../src/ui/validation/validation-workbench-target";

const project = "beaver";
const historical = {
  id: "visual-flow",
  projectId: project,
  revision: 3,
  definition: { name: "冻结场景", retiredReason: "" },
} as Flow;
const current = {
  ...historical,
  revision: 8,
  definition: { ...historical.definition, name: "当前场景" },
};
const visual = {
  id: "visual-run",
  projectId: project,
  kind: "visual",
  flow: historical,
};
const code = { id: "code-run", projectId: project, kind: "code", flow: null };

test("an aged requested run is not an implicit choice to run GUT", () => {
  const hidden = validationWorkbenchTarget(
    project,
    { runId: visual.id },
    [current],
    [code],
  );
  assert.deepEqual(hidden, { kind: "history", flowId: "" });
  assert.equal(validationWorkbenchRunAction(hidden), undefined);
  for (const choice of [{}, { flowId: "code" }, { runId: code.id }]) {
    assert.deepEqual(
      validationWorkbenchRunAction(
        validationWorkbenchTarget(project, choice, [current], [code]),
      ),
      { method: "validation.code.run", payload: {} },
    );
  }
});

test("a frozen archived flow is readable but current execution requires exact present scope and revision", () => {
  const unrelated = { ...current, id: "another-flow" };
  const others = { ...current, projectId: "other" };
  const selected = { runId: visual.id };
  const readOnly = validationWorkbenchTarget(
    project,
    selected,
    [unrelated, others],
    [visual],
  );
  assert.deepEqual(readOnly, {
    kind: "visual",
    flowId: historical.id,
    historical,
    current: undefined,
  });
  assert.equal(validationWorkbenchRunAction(readOnly), undefined);
  assert.equal(canRerunValidationHistory(project, visual), true);
  assert.deepEqual(
    validationWorkbenchRunAction(
      validationWorkbenchTarget(project, selected, [others, current], [visual]),
    ),
    {
      method: "validation.flow.run",
      payload: { flowId: current.id, expectedRevision: 8 },
    },
  );
  const retired = {
    ...current,
    definition: { ...current.definition, retiredReason: "新版已替换" },
  };
  assert.equal(
    validationWorkbenchRunAction(
      validationWorkbenchTarget(project, selected, [retired], [visual]),
    ),
    undefined,
  );
  assert.equal(
    validationWorkbenchRunAction(
      validationWorkbenchTarget(
        project,
        { flowId: "missing" },
        [retired],
        [visual],
      ),
    ),
    undefined,
  );
});

test("missing, foreign or contradictory frozen definitions cannot queue a misleading historical rerun", () => {
  for (const old of [
    { ...visual, flow: null },
    { ...visual, flow: { ...historical, projectId: "other" } },
    { ...visual, projectId: "other" },
    { ...visual, flow: { ...historical, id: "" } },
    { ...visual, kind: "objectPreview" },
    { ...code, flow: historical },
  ]) {
    assert.equal(canRerunValidationHistory(project, old), false);
    assert.deepEqual(
      validationWorkbenchTarget(project, { runId: old.id }, [current], [old]),
      {
        kind: "history",
        flowId: "",
      },
    );
  }
  assert.equal(canRerunValidationHistory(project, code), true);
});
