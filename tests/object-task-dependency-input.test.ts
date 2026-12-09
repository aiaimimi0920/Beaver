import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectTaskPlanSchema } from "../src/shared/object-tasks";
import {
  ObjectTaskDependencyInput,
  dependencyPickerOptions,
  parseObjectTaskDependencyInput,
} from "../src/ui/object-tasks/ObjectTaskDependencyInput";
import { objectTaskSnapshot } from "./fixtures/object-tasks";

test("type or paste multiple dependencies without merging their IDs", () => {
  assert.deepEqual(parseObjectTaskDependencyInput("terrain,"), ["terrain"]);
  assert.deepEqual(parseObjectTaskDependencyInput("terrain,   lighting"), [
    "terrain",
    "lighting",
  ]);
  assert.deepEqual(parseObjectTaskDependencyInput(" camera， terrain, "), [
    "camera",
    "terrain",
  ]);
});

test("keep dependency order, repeated IDs and valid task-identifier punctuation", () => {
  assert.deepEqual(
    parseObjectTaskDependencyInput("first.1, hero_mesh-v2, first.1, light:01"),
    ["first.1", "hero_mesh-v2", "first.1", "light:01"],
  );
  assert.deepEqual(parseObjectTaskDependencyInput(" , ，,   "), []);
});

test("do not sanitize invalid task IDs into a different valid graph", () => {
  const ids = parseObjectTaskDependencyInput("terrain，invalid id");
  assert.deepEqual(ids, ["terrain", "invalid id"]);
  assert.equal(
    objectTaskPlanSchema.safeParse({
      tasks: [
        {
          id: "boss",
          title: "Boss",
          prompt: "Synthetic task",
          acceptance: "",
          granularity: "coarse",
          dependsOn: ids,
        },
      ],
    }).success,
    false,
  );
});

test("render actual dependency IDs with the existing accessible field label without edits", () => {
  const html = renderToStaticMarkup(
    createElement(ObjectTaskDependencyInput, {
      ids: ["lighting", "terrain"],
      onChange: () => assert.fail("render must not change dependencies"),
    }),
  );
  assert.match(html, /依赖任务 ID（逗号分隔）/);
  assert.match(html, /value="lighting, terrain"/);
});

test("picker binds draft and committed labels to exact IDs in this project without altering manual dependencies", () => {
  const plan = objectTaskPlanSchema.parse({
    tasks: ["owner", "Draft-B", "already", "cancelled", "draft-a"].map(
      (id) => ({
        id,
        title: "Same title",
        prompt: "Synthetic output",
        acceptance: "",
        granularity: "coarse",
      }),
    ),
  });
  const snapshot = objectTaskSnapshot("p");
  const template = snapshot.tasks.find((task) => task.id === "coarse")!;
  snapshot.tasks = [
    { ...template, id: "Draft-B", title: "Prior committed caption" },
    { ...template, id: "saved", title: "Same title", status: "accepted" },
    { ...template, id: "cancelled", status: "cancelled" },
    { ...template, id: "foreign", projectId: "other" },
  ];
  const ids = ["opaque", "already", "opaque"];
  const picker = { projectId: "p", taskId: "owner", draft: { plan, snapshot } };
  assert.deepEqual(dependencyPickerOptions(picker, ids), [
    { id: "Draft-B", title: "Same title", saved: false },
    { id: "draft-a", title: "Same title", saved: false },
    { id: "saved", title: "Same title", saved: true },
  ]);
  assert.deepEqual(ids, ["opaque", "already", "opaque"]);
});

test("closed picker renders its normal manual ID input and no available option bodies", () => {
  const plan = objectTaskPlanSchema.parse({});
  const snapshot = objectTaskSnapshot("p");
  const html = renderToStaticMarkup(
    createElement(ObjectTaskDependencyInput, {
      ids: ["manual"],
      onChange: () => assert.fail("render must not edit a dependency"),
      picker: { projectId: "p", taskId: "owner", draft: { plan, snapshot } },
    }),
  );
  assert.match(html, /从当前项目选择依赖/);
  assert.match(html, /value="manual"/);
  assert.doesNotMatch(html, /<option|搜索依赖任务|添加此依赖/);
});
