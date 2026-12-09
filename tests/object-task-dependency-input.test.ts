import assert from "node:assert/strict";
import test from "node:test";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { objectTaskPlanSchema } from "../src/shared/object-tasks";
import {
  ObjectTaskDependencyInput,
  parseObjectTaskDependencyInput,
} from "../src/ui/object-tasks/ObjectTaskDependencyInput";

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
