import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectTaskPlanSchema } from "../src/shared/object-tasks";
import { ObjectTaskDraftEditor } from "../src/ui/object-tasks/ObjectTaskDraftEditor";
import { ObjectTaskWorkspace } from "../src/ui/object-tasks/object-task-workspace";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

const plan = objectTaskPlanSchema.parse({
  objects: [{ id: "wand", name: "Draft wand", category: "模型" }],
  tasks: [
    {
      id: "model",
      granularity: "medium",
      title: "Build wand",
      prompt: "Make the silhouette clear",
      acceptance: "Expected silhouette",
      objectId: "wand",
    },
    {
      id: "outside",
      granularity: "medium",
      title: "Use a catalog object",
      prompt: "Keep this existing asset",
      acceptance: "",
      objectId: "registered-unused-object",
    },
  ],
});

async function ready() {
  const calls: string[] = [];
  const workspace = new ObjectTaskWorkspace("p", async (method) => {
    calls.push(method);
    if (method === "objectTask.snapshot") return objectTaskSnapshot();
    if (method === "objectTask.getDraft")
      return {
        projectId: "p",
        id: "object-task-plan",
        revision: 3,
        planRevision: 1,
        plan,
      };
    throw new Error("unexpected native write");
  });
  assert.equal(await workspace.refresh(), true);
  const render = () => {
    const state = workspace.getSnapshot();
    assert.equal(state.kind, "ready");
    return renderToStaticMarkup(
      createElement(ObjectTaskDraftEditor, { workspace, state }),
    );
  };
  return { workspace, calls, render };
}

test("the draft displays an omitted ID as its current binding, not an empty value", async () => {
  const { workspace, calls, render } = await ready();
  assert.match(
    render(),
    /<option value="wand" selected="">Draft wand<\/option>/,
  );
  workspace.updatePlan((current) => ({ ...current, objects: [] }));
  const html = render();
  assert.match(
    html,
    /<option value="wand"[^>]*disabled=""[^>]*selected="">wand（未列出，保留原绑定）<\/option>/,
  );
  assert.match(
    html,
    /<option value="registered-unused-object"[^>]*disabled=""[^>]*selected="">registered-unused-object（未列出，保留原绑定）<\/option>/,
  );
  assert.match(html, /<option value="">未绑定对象<\/option>/);
  assert.match(html, /<option value="hero">hero（已提交）<\/option>/);
  const state = workspace.getSnapshot();
  assert.equal(state.kind, "ready");
  assert.equal(state.plan.tasks[0]?.objectId, "wand");
  assert.equal(state.plan.tasks[1]?.objectId, "registered-unused-object");
  assert.deepEqual(calls, ["objectTask.snapshot", "objectTask.getDraft"]);
});

test("an ID added back to the visible sources shows its current label without rebinding", async () => {
  const { workspace, render } = await ready();
  workspace.updatePlan((current) => ({
    ...current,
    objects: [
      ...current.objects,
      {
        id: "registered-unused-object",
        name: "Newly listed object",
        category: "模型",
      },
    ],
  }));
  const html = render();
  assert.match(
    html,
    /<option value="registered-unused-object" selected="">Newly listed object<\/option>/,
  );
  assert.doesNotMatch(html, /registered-unused-object（未列出/);
});
